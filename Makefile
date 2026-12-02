.DEFAULT_GOAL := ajuda
SHELL := /bin/bash
VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
TAILWIND := tools/tailwindcss

# Runtime de container: usa podman se disponível (rootless, padrão no Fedora),
# senão docker. Sobrescreva com: make COMPOSE="docker compose" infra-up
COMPOSE ?= $(shell command -v podman >/dev/null 2>&1 && echo "podman compose" || echo "docker compose")

# Porta da aplicação. Sobrescreva com: make PORTA=8010 dev
PORTA ?= 8000

.PHONY: ajuda bootstrap venv deps requirements env infra-up infra-down app-up app-down app-logs observabilidade-up observabilidade-down ia-testar migrate seed publicar-termos seed-demo \
        dev worker css css-watch lint fmt tipos test test-rapido ci limpar \
        nova-migration psql

ajuda:  ## Lista os alvos disponíveis
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# --- Setup -----------------------------------------------------------------
venv:  ## Cria a venv com Python 3.12
	python3.12 -m venv $(VENV)
	$(PIP) install -U pip

deps: venv  ## Instala as versões fixas do requirements.txt e o projeto em modo editável
	$(PIP) install -r requirements.txt
	$(PIP) install --no-deps -e .

requirements:  ## Reinstala pelas faixas do pyproject.toml e regenera o requirements.txt
	$(PIP) install -U -e ".[dev,armazenamento]"
	@{ sed -n '1,/^$$/p' requirements.txt; $(PIP) freeze --exclude-editable | grep -v '^-e'; } > requirements.txt.novo
	mv requirements.txt.novo requirements.txt
	@echo "requirements.txt atualizado. Rode 'make ci' antes de comitar."

bootstrap: deps infra-up  ## Setup completo: .env + venv + deps + banco + migrations + seed
	./scripts/esperar_postgres.sh
	$(MAKE) migrate
	$(MAKE) seed
	@echo ""
	@echo "Pronto. Rode 'make dev' e abra http://localhost:$(PORTA)"

# --- Infra -----------------------------------------------------------------
env:  ## Cria o .env ou completa os segredos que faltam (nunca sobrescreve)
	python3 scripts/gerar_env.py

infra-up: env  ## Sobe Postgres+pgvector, Mailpit e MinIO
	$(COMPOSE) up -d db mailpit minio

infra-down:  ## Derruba os containers (mantém os dados no volume pgdata)
	$(COMPOSE) down

psql:  ## Abre um psql no banco de desenvolvimento
	$(COMPOSE) exec db psql -U psiconnect -d psiconnect

app-up: infra-up  ## Constrói a imagem e sobe app (porta 8000) + worker no podman
	./scripts/esperar_postgres.sh
	$(MAKE) migrate
	$(MAKE) seed
	$(COMPOSE) --profile app up -d --build --force-recreate app worker
	@echo "App em http://localhost:8000 (logs: make app-logs)"

app-down:  ## Derruba app e worker (a infra continua de pé)
	$(COMPOSE) --profile app stop app worker
	$(COMPOSE) --profile app rm -f app worker

observabilidade-up:  ## Sobe Prometheus (127.0.0.1:9095) e Grafana (http://localhost:3000)
	@grep -q '^METRICAS_TOKEN=.\+' .env || { echo "METRICAS_TOKEN vazio no .env: rode make env"; exit 1; }
	@sed -n 's/^METRICAS_TOKEN=//p' .env | tr -d '\n' > observabilidade/.metricas_token
	@chmod 644 observabilidade/.metricas_token
	$(COMPOSE) --profile observabilidade up -d prometheus grafana
	@echo "Grafana em http://localhost:3000 (usuário admin, senha GRAFANA_SENHA_ADMIN do .env)"

observabilidade-down:  ## Derruba Prometheus e Grafana (os dados ficam nos volumes)
	$(COMPOSE) --profile observabilidade stop prometheus grafana
	$(COMPOSE) --profile observabilidade rm -f prometheus grafana

ia-testar:  ## Uma chamada curta à IA configurada; mostra tokens, custo e saldo
	$(VENV)/bin/python -m app.ferramentas.testar_ia

app-logs:  ## Acompanha os logs de app e worker
	podman logs -f psiconnect-app & podman logs -f psiconnect-worker

# --- Banco -----------------------------------------------------------------
migrate:  ## Aplica todas as migrations
	$(VENV)/bin/alembic upgrade head

nova-migration:  ## Gera uma migration. Uso: make nova-migration m="descricao"
	$(VENV)/bin/alembic revision --autogenerate -m "$(m)"
	$(VENV)/bin/ruff format alembic/versions/
	@echo "Revise a migration gerada: ENUMs novos precisam de DROP TYPE no downgrade."

seed:  ## Popula taxonomias, planos, parâmetros e termos
	$(PY) -m app.seeds

publicar-termos:  ## Publica nova versão dos termos cujo texto mudou no código
	$(PY) -m app.seeds --publicar-termos

seed-demo:  ## Cria usuários e dados de demonstração
	$(PY) -m app.seeds --demo

# --- Execução --------------------------------------------------------------
dev:  ## Sobe a aplicação com reload (make PORTA=8010 dev para trocar a porta)
	$(VENV)/bin/uvicorn app.main:app --reload --port $(PORTA)

worker:  ## Sobe o worker (outbox, salas T-20min, expiração de reservas)
	$(PY) -m app.workers

# --- CSS (só dev; produção usa o app/static/css/app.css commitado) ---------
css:  ## Compila o Tailwind uma vez
	$(TAILWIND) -i app/static/src/input.css -o app/static/css/app.css --minify

css-watch:  ## Compila o Tailwind em modo watch
	$(TAILWIND) -i app/static/src/input.css -o app/static/css/app.css --watch

# --- Qualidade -------------------------------------------------------------
lint:  ## ruff check + format --check
	$(VENV)/bin/ruff check app tests
	$(VENV)/bin/ruff format --check app tests

fmt:  ## Formata e corrige o que der
	$(VENV)/bin/ruff check --fix app tests
	$(VENV)/bin/ruff format app tests

tipos:  ## mypy strict
	$(VENV)/bin/mypy app

test:  ## Suíte completa com cobertura
	$(VENV)/bin/pytest --cov=app --cov-report=term-missing

test-rapido:  ## Só os testes que não exigem infra
	$(VENV)/bin/pytest -m "not lento and not e2e"

ci: lint tipos test  ## Tudo o que o CI roda

limpar:  ## Remove caches
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage
	find . -type d -name __pycache__ -not -path "./.venv/*" -exec rm -rf {} +
