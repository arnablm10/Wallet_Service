"""Wallet operations and SQLite persistence."""

import hashlib
import json
import os
import sqlite3
import uuid


class WalletError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Wallet:
    def __init__(self, database_path=None):
        self.database_path = database_path or os.environ.get("WALLET_DB", "wallet.sqlite3")
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY,
                    balance_paise INTEGER NOT NULL CHECK(balance_paise >= 0)
                );
                CREATE TABLE IF NOT EXISTS idempotency (
                    key TEXT PRIMARY KEY,
                    operation TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    response TEXT NOT NULL
                );
                """
            )

    def connect(self):
        db = sqlite3.connect(self.database_path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @staticmethod
    def amount(value):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise WalletError(400, "amount_paise must be a positive integer")
        return value

    @staticmethod
    def fingerprint(operation, payload):
        raw = json.dumps([operation, payload], sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _idempotent(self, db, key, operation, payload, perform):
        fingerprint = self.fingerprint(operation, payload)
        if key:
            old = db.execute("SELECT * FROM idempotency WHERE key = ?", (key,)).fetchone()
            if old:
                if old["operation"] != operation or old["fingerprint"] != fingerprint:
                    raise WalletError(409, "Idempotency-Key was already used for a different request")
                return json.loads(old["response"])
        result = perform()
        if key:
            db.execute(
                "INSERT INTO idempotency(key, operation, fingerprint, response) VALUES (?, ?, ?, ?)",
                (key, operation, fingerprint, json.dumps(result, separators=(",", ":"))),
            )
        return result

    def create_account(self):
        account_id = str(uuid.uuid4())
        with self.connect() as db:
            db.execute("INSERT INTO accounts(id, balance_paise) VALUES (?, 0)", (account_id,))
        return {"account_id": account_id, "balance_paise": 0}

    def balance(self, account_id):
        with self.connect() as db:
            row = db.execute("SELECT balance_paise FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row is None:
            raise WalletError(404, "Account not found")
        return {"account_id": account_id, "balance_paise": row["balance_paise"]}

    def deposit(self, account_id, amount, key=None):
        amount = self.amount(amount)
        payload = {"account_id": account_id, "amount_paise": amount}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")

            def perform():
                cur = db.execute("UPDATE accounts SET balance_paise = balance_paise + ? WHERE id = ?", (amount, account_id))
                if cur.rowcount == 0:
                    raise WalletError(404, "Account not found")
                row = db.execute("SELECT balance_paise FROM accounts WHERE id = ?", (account_id,)).fetchone()
                return {"account_id": account_id, "balance_paise": row["balance_paise"]}

            return self._idempotent(db, key, "deposit", payload, perform)

    def transfer(self, from_account, to_account, amount, key=None):
        amount = self.amount(amount)
        if from_account == to_account:
            raise WalletError(400, "from_account_id and to_account_id must differ")
        payload = {"from_account_id": from_account, "to_account_id": to_account, "amount_paise": amount}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")

            def perform():
                source = db.execute("SELECT balance_paise FROM accounts WHERE id = ?", (from_account,)).fetchone()
                target = db.execute("SELECT balance_paise FROM accounts WHERE id = ?", (to_account,)).fetchone()
                if source is None or target is None:
                    raise WalletError(404, "Account not found")
                if source["balance_paise"] < amount:
                    raise WalletError(409, "Insufficient funds")
                db.execute("UPDATE accounts SET balance_paise = balance_paise - ? WHERE id = ?", (amount, from_account))
                db.execute("UPDATE accounts SET balance_paise = balance_paise + ? WHERE id = ?", (amount, to_account))
                return {
                    "from_account_id": from_account,
                    "to_account_id": to_account,
                    "amount_paise": amount,
                    "from_balance_paise": source["balance_paise"] - amount,
                    "to_balance_paise": target["balance_paise"] + amount,
                }

            return self._idempotent(db, key, "transfer", payload, perform)
