package main

import (
	"context"
	"log"
	"os"
	"os/signal"
	"sync"
	"syscall"

	"github.com/fmstephe/matching_engine/config"
	"github.com/fmstephe/matching_engine/rediscoordinator"
	"github.com/redis/go-redis/v9"
)

func main() {
	cfg := config.Load()

	rdb := redis.NewClient(&redis.Options{
		Addr: cfg.RedisAddr,
	})
	defer rdb.Close()

	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()

	// Ping Redis before starting to surface misconfiguration early.
	if err := rdb.Ping(ctx).Err(); err != nil {
		log.Fatalf("cannot reach Redis at %s: %v", cfg.RedisAddr, err)
	}

	log.Printf("OME starting — markets: %v  redis: %s", cfg.Markets, cfg.RedisAddr)

	var wg sync.WaitGroup
	for _, marketID := range cfg.Markets {
		wg.Add(1)
		go func(mid string) {
			defer wg.Done()
			c := rediscoordinator.New(rdb, mid, cfg.Group)
			if err := c.Start(ctx); err != nil {
				log.Printf("[ome/%s] coordinator exited: %v", mid, err)
			}
		}(marketID)
	}
	wg.Wait()
	log.Println("OME shut down")
}
