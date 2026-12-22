.PHONY: backend-dev backend-test backend-evals frontend-dev docker-up

backend-dev:
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8080

backend-test:
	cd backend && .venv/bin/ruff check app evals tests && .venv/bin/pytest tests -v

backend-evals:
	cd backend && .venv/bin/python -m evals.run_evals

frontend-dev:
	cd frontend && npm run dev

docker-up:
	docker compose up --build
