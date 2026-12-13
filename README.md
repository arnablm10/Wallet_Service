# Wallet_Service

A small HTTP service for balances in integer paise. It uses only Python's standard library and persists to SQLite.

## Install and run

```sh
python -m pip install -e .
python -m wallet_service.api
```

The service listens on `http://127.0.0.1:8000`. Set `WALLET_DB`, `WALLET_HOST`, or `WALLET_PORT` to configure storage or binding.

## Endpoints

- `POST /accounts` — create an account; returns `account_id` and a zero balance.
- `POST /accounts/{account_id}/deposit` — JSON body `{"amount_paise": 500}`.
- `POST /transfers` — JSON body `{"from_account_id":"…","to_account_id":"…","amount_paise":100}`.
- `GET /accounts/{account_id}/balance` — read the balance.

Send an `Idempotency-Key` header with deposit or transfer requests to make retries safe. Reusing a key with a different operation or payload returns `409 Conflict`. Errors are JSON objects with an `error` field. Amounts must be positive integers; transfers reject insufficient funds and are committed atomically.

## Tests

After installing in editable mode, run:

```sh
python -m unittest discover -s tests -v
```
