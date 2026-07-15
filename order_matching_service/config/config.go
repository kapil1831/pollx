package config

import (
	"os"
	"strings"
)

type Config struct {
	RedisAddr string
	Markets   []string
	Group     string
}

func Load() Config {
	return Config{
		RedisAddr: getEnv("REDIS_ADDR", "redis:6379"),
		Markets:   strings.Split(getEnv("MARKETS", "mkt-001"), ","),
		Group:     getEnv("OME_GROUP", "ome-workers"),
	}
}

func getEnv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
