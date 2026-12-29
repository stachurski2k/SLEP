# Variables - Default to 'statistics' if no app is specified
.PHONY: help build run run-dev up up-gpu down test-integration

help: ## Show this help message
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

build:
	docker compose build

run: 
	docker compose up s3 data-collection-api data-collection-worker data-collection-flower postgres redis data-collection-frontend docs -d

run-dev: 
	docker compose up s3-dev data-collection-api data-collection-worker data-collection-flower postgres redis data-collection-frontend docs -d

# Cała aplikacja: data-collector + language-learning (frontendy, backendy, worker, model-service, bazy, S3)
APP_SERVICES = s3-dev redis postgres \
	data-collection-api data-collection-worker data-collection-flower data-collection-frontend \
	language-learning-api language-learning-frontend model-service docs

up: ## Start data-collector + language-learning (model-service on CPU)
	docker compose up -d --build --wait $(APP_SERVICES)
	@echo "Data collector:     https://localhost:3444"
	@echo "Language learning:  https://localhost:3443/login"

up-gpu: ## Start everything, model-service on NVIDIA GPU
	docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build --wait $(APP_SERVICES)
	@echo "Data collector:     https://localhost:3444"
	@echo "Language learning:  https://localhost:3443/login"

down: ## Stop all containers
	docker compose down

test-integration: ## Integration tests LL <-> model-service on a throwaway stack (tests/integration)
	./tests/integration/run.sh
