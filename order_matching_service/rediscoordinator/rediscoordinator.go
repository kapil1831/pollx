package rediscoordinator

import (
	"context"
	"fmt"
	"hash/fnv"
	"log"
	"strconv"
	"sync"
	"time"

	"github.com/fmstephe/matching_engine/coordinator"
	"github.com/fmstephe/matching_engine/matcher"
	"github.com/fmstephe/matching_engine/msg"
	"github.com/google/uuid"
	"github.com/redis/go-redis/v9"
)

const priceScale = uint64(100) // prices stored as integer cents

type orderRecord struct {
	orderID  string
	traderID uint32
	tradeID  uint32
	price    uint64 // scaled (cents)
	amount   uint64 // current remaining quantity
}

// RedisCoordinator wires a Redis Streams input/output queue to an in-memory
// fmstephe/matching_engine matcher.  One instance manages one market.
type RedisCoordinator struct {
	rdb       *redis.Client
	marketID  string
	stockID   uint64 // fnv64a hash of marketID
	inStream  string // orders:commands:{marketID}
	outStream string // trade:events
	group     string
	consumer  string

	mu           sync.Mutex
	orders       map[string]*orderRecord // order_id → record
	byTradeID    map[uint32]*orderRecord // tradeID  → record
	users        map[string]uint32       // user_id  → traderID
	nextTradeID  uint32
	nextTraderID uint32
}

func New(rdb *redis.Client, marketID, group string) *RedisCoordinator {
	return &RedisCoordinator{
		rdb:       rdb,
		marketID:  marketID,
		stockID:   hashMarketID(marketID),
		inStream:  fmt.Sprintf("orders:commands:%s", marketID),
		outStream: "trade:events",
		group:     group,
		consumer:  fmt.Sprintf("ome-%s", marketID),
		orders:    make(map[string]*orderRecord),
		byTradeID: make(map[uint32]*orderRecord),
		users:     make(map[string]uint32),
		// IDs start at 1; 0 is invalid in the matching engine
		nextTradeID:  1,
		nextTraderID: 1,
	}
}

// Start blocks until ctx is cancelled.  It spawns the matcher and the Redis
// publisher goroutine, then loops reading from Redis in the caller goroutine.
func (c *RedisCoordinator) Start(ctx context.Context) error {
	// Create consumer group; ignore "already exists" error.
	c.rdb.XGroupCreateMkStream(ctx, c.inStream, c.group, "0")

	m := matcher.NewMatcher(1 << 20)
	inChan := coordinator.NewChanReaderWriter(1000)
	outChan := coordinator.NewChanReaderWriter(1000)
	m.Config(c.consumer, inChan, outChan)

	go m.Run()
	go c.publishToRedis(ctx, outChan)

	// Reprocess messages that were delivered but not ACKed before last crash.
	c.processPending(ctx, inChan)

	// Block here reading new messages.
	c.consumeFromRedis(ctx, inChan)
	return nil
}

// consumeFromRedis blocks, reading new (un-delivered) messages from the stream.
func (c *RedisCoordinator) consumeFromRedis(ctx context.Context, inChan coordinator.MsgWriter) {
	for {
		streams, err := c.rdb.XReadGroup(ctx, &redis.XReadGroupArgs{
			Group:    c.group,
			Consumer: c.consumer,
			Streams:  []string{c.inStream, ">"},
			Count:    1,
			Block:    0,
		}).Result()
		if err != nil {
			if ctx.Err() != nil {
				return
			}
			log.Printf("[ome/%s] XReadGroup error: %v — retrying in 1s", c.marketID, err)
			time.Sleep(time.Second)
			continue
		}
		for _, entry := range streams[0].Messages {
			c.processEntry(ctx, entry.Values, entry.ID, inChan)
		}
	}
}

// processPending re-delivers messages in the PEL (from before the last crash).
// Uses stream offset "0" which returns pending-but-unacked entries immediately.
func (c *RedisCoordinator) processPending(ctx context.Context, inChan coordinator.MsgWriter) {
	for {
		streams, err := c.rdb.XReadGroup(ctx, &redis.XReadGroupArgs{
			Group:    c.group,
			Consumer: c.consumer,
			Streams:  []string{c.inStream, "0"},
			Count:    100,
		}).Result()
		if err != nil || len(streams) == 0 || len(streams[0].Messages) == 0 {
			return
		}
		for _, entry := range streams[0].Messages {
			c.processEntry(ctx, entry.Values, entry.ID, inChan)
		}
	}
}

func (c *RedisCoordinator) processEntry(ctx context.Context, values map[string]interface{}, msgID string, inChan coordinator.MsgWriter) {
	m := c.parseIncoming(values)
	if m != nil {
		inChan.Write(*m)
	}
	c.rdb.XAck(ctx, c.inStream, c.group, msgID)
}

// publishToRedis drains the matcher's output channel and publishes to trade:events.
// The matcher always emits output in one of two patterns:
//   - A pair  (buy-result, sell-result) for FULL/PARTIAL fills
//   - A single message for CANCELLED / NOT_CANCELLED
func (c *RedisCoordinator) publishToRedis(ctx context.Context, outChan coordinator.MsgReader) {
	for {
		m1 := outChan.Read()
		switch m1.Kind {
		case msg.FULL, msg.PARTIAL:
			// The matcher always writes the sell result immediately after the buy result.
			m2 := outChan.Read()
			c.handleTradeResult(ctx, m1, m2)
		case msg.CANCELLED:
			c.handleCancelled(ctx, m1)
		case msg.NOT_CANCELLED:
			log.Printf("[ome/%s] NOT_CANCELLED for tradeID=%d — order already matched or unknown", c.marketID, m1.TradeId)
		case msg.SHUTDOWN:
			return
		default:
			log.Printf("[ome/%s] unexpected output kind: %v", c.marketID, m1.Kind)
		}
	}
}

// parseIncoming converts a Redis stream entry into a msg.Message for the matcher.
func (c *RedisCoordinator) parseIncoming(values map[string]interface{}) *msg.Message {
	switch str(values["type"]) {
	case "OrderPlaced":
		return c.buildOrderMessage(values)
	case "OrderCancelled":
		return c.buildCancelMessage(values)
	default:
		log.Printf("[ome/%s] unknown message type: %s", c.marketID, str(values["type"]))
		return nil
	}
}

func (c *RedisCoordinator) buildOrderMessage(v map[string]interface{}) *msg.Message {
	orderID := str(v["order_id"])
	userID := str(v["user_id"])
	side := str(v["side"])

	pricef, err := strconv.ParseFloat(str(v["price"]), 64)
	if err != nil || pricef <= 0 {
		log.Printf("[ome/%s] invalid price %q on order %s", c.marketID, str(v["price"]), orderID)
		return nil
	}
	qty, err := strconv.ParseUint(str(v["qty"]), 10, 64)
	if err != nil || qty == 0 {
		log.Printf("[ome/%s] invalid qty %q on order %s", c.marketID, str(v["qty"]), orderID)
		return nil
	}

	var kind msg.MsgKind
	switch side {
	case "BUY":
		kind = msg.BUY
	case "SELL":
		kind = msg.SELL
	default:
		log.Printf("[ome/%s] invalid side %q on order %s", c.marketID, side, orderID)
		return nil
	}

	price := uint64(pricef * float64(priceScale))

	c.mu.Lock()
	traderID := c.getOrCreateTraderIDLocked(userID)
	tradeID := c.nextTradeID
	c.nextTradeID++
	rec := &orderRecord{
		orderID:  orderID,
		traderID: traderID,
		tradeID:  tradeID,
		price:    price,
		amount:   qty,
	}
	c.orders[orderID] = rec
	c.byTradeID[tradeID] = rec
	c.mu.Unlock()

	return &msg.Message{
		Kind:     kind,
		Price:    price,
		Amount:   qty,
		TraderId: traderID,
		TradeId:  tradeID,
		StockId:  c.stockID,
	}
}

func (c *RedisCoordinator) buildCancelMessage(v map[string]interface{}) *msg.Message {
	orderID := str(v["order_id"])

	c.mu.Lock()
	rec := c.orders[orderID]
	c.mu.Unlock()

	if rec == nil {
		log.Printf("[ome/%s] cancel for unknown order %s — ignoring", c.marketID, orderID)
		return nil
	}

	// Cancel message must mirror the original order's fields so the matcher
	// can reconstruct the same GUID (CombineInt32(TraderId, TradeId)) for lookup.
	return &msg.Message{
		Kind:     msg.CANCEL,
		Price:    rec.price,
		Amount:   rec.amount,
		TraderId: rec.traderID,
		TradeId:  rec.tradeID,
		StockId:  c.stockID,
	}
}

func (c *RedisCoordinator) handleTradeResult(ctx context.Context, buyMsg, sellMsg msg.Message) {
	c.mu.Lock()
	buyRec := c.byTradeID[buyMsg.TradeId]
	sellRec := c.byTradeID[sellMsg.TradeId]
	c.mu.Unlock()

	if buyRec == nil || sellRec == nil {
		log.Printf("[ome/%s] trade result for unknown order(s): buy tradeID=%d sell tradeID=%d",
			c.marketID, buyMsg.TradeId, sellMsg.TradeId)
		return
	}

	filledQty := buyMsg.Amount
	price := formatPrice(buyMsg.Price)
	ts := nowMs()

	buyRemaining := uint64(0)
	if buyMsg.Kind == msg.PARTIAL {
		buyRemaining = buyRec.amount - filledQty
	}
	sellRemaining := uint64(0)
	if sellMsg.Kind == msg.PARTIAL {
		sellRemaining = sellRec.amount - filledQty
	}

	pipe := c.rdb.Pipeline()
	pipe.XAdd(ctx, &redis.XAddArgs{
		Stream: c.outStream,
		Values: map[string]interface{}{
			"type":          "TradeFilled",
			"trade_id":      uuid.NewString(),
			"market_id":     c.marketID,
			"buy_order_id":  buyRec.orderID,
			"sell_order_id": sellRec.orderID,
			"price":         price,
			"qty":           strconv.FormatUint(filledQty, 10),
			"timestamp":     ts,
		},
	})
	pipe.XAdd(ctx, &redis.XAddArgs{
		Stream: c.outStream,
		Values: map[string]interface{}{
			"type":          "OrderStatusUpdated",
			"order_id":      buyRec.orderID,
			"market_id":     c.marketID,
			"status":        fillStatus(buyMsg.Kind),
			"filled_qty":    strconv.FormatUint(filledQty, 10),
			"remaining_qty": strconv.FormatUint(buyRemaining, 10),
			"timestamp":     ts,
		},
	})
	pipe.XAdd(ctx, &redis.XAddArgs{
		Stream: c.outStream,
		Values: map[string]interface{}{
			"type":          "OrderStatusUpdated",
			"order_id":      sellRec.orderID,
			"market_id":     c.marketID,
			"status":        fillStatus(sellMsg.Kind),
			"filled_qty":    strconv.FormatUint(filledQty, 10),
			"remaining_qty": strconv.FormatUint(sellRemaining, 10),
			"timestamp":     ts,
		},
	})
	if _, err := pipe.Exec(ctx); err != nil {
		log.Printf("[ome/%s] pipeline exec error: %v", c.marketID, err)
	}

	c.mu.Lock()
	if buyMsg.Kind == msg.FULL {
		delete(c.orders, buyRec.orderID)
		delete(c.byTradeID, buyRec.tradeID)
	} else {
		buyRec.amount = buyRemaining
	}
	if sellMsg.Kind == msg.FULL {
		delete(c.orders, sellRec.orderID)
		delete(c.byTradeID, sellRec.tradeID)
	} else {
		sellRec.amount = sellRemaining
	}
	c.mu.Unlock()
}

func (c *RedisCoordinator) handleCancelled(ctx context.Context, m msg.Message) {
	c.mu.Lock()
	rec := c.byTradeID[m.TradeId]
	c.mu.Unlock()

	if rec == nil {
		log.Printf("[ome/%s] CANCELLED result for unknown tradeID=%d", c.marketID, m.TradeId)
		return
	}

	c.rdb.XAdd(ctx, &redis.XAddArgs{
		Stream: c.outStream,
		Values: map[string]interface{}{
			"type":          "OrderStatusUpdated",
			"order_id":      rec.orderID,
			"market_id":     c.marketID,
			"status":        "CANCELLED",
			"filled_qty":    "0",
			"remaining_qty": strconv.FormatUint(rec.amount, 10),
			"timestamp":     nowMs(),
		},
	})

	c.mu.Lock()
	delete(c.orders, rec.orderID)
	delete(c.byTradeID, rec.tradeID)
	c.mu.Unlock()
}

// getOrCreateTraderIDLocked returns the uint32 traderID for a user_id string.
// Caller must hold c.mu.
func (c *RedisCoordinator) getOrCreateTraderIDLocked(userID string) uint32 {
	if id, ok := c.users[userID]; ok {
		return id
	}
	id := c.nextTraderID
	c.nextTraderID++
	c.users[userID] = id
	return id
}

func hashMarketID(marketID string) uint64 {
	h := fnv.New64a()
	h.Write([]byte(marketID))
	v := h.Sum64()
	if v == 0 {
		return 1 // StockId must be non-zero
	}
	return v
}

func formatPrice(price uint64) string {
	return fmt.Sprintf("%d.%02d", price/priceScale, price%priceScale)
}

func fillStatus(kind msg.MsgKind) string {
	if kind == msg.FULL {
		return "FILLED"
	}
	return "PARTIALLY_FILLED"
}

func nowMs() string {
	return strconv.FormatInt(time.Now().UnixMilli(), 10)
}

func str(v interface{}) string {
	if s, ok := v.(string); ok {
		return s
	}
	return fmt.Sprintf("%v", v)
}
