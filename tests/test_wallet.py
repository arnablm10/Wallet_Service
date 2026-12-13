import concurrent.futures
import os
import tempfile
import threading
import unittest

from wallet_service import Wallet, WalletError


class WalletTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "wallet.sqlite3")
        self.wallet = Wallet(self.db_path)
        self.a = self.wallet.create_account()["account_id"]
        self.b = self.wallet.create_account()["account_id"]

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_transfer_succeeds_and_moves_exact_paise(self):
        self.wallet.deposit(self.a, 5000)
        result = self.wallet.transfer(self.a, self.b, 1750)
        self.assertEqual(result["from_balance_paise"], 3250)
        self.assertEqual(result["to_balance_paise"], 1750)
        self.assertEqual(self.wallet.balance(self.a)["balance_paise"] + self.wallet.balance(self.b)["balance_paise"], 5000)

    def test_transfer_is_refused_without_changing_balances(self):
        self.wallet.deposit(self.a, 100)
        with self.assertRaises(WalletError) as error:
            self.wallet.transfer(self.a, self.b, 101)
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(self.wallet.balance(self.a)["balance_paise"], 100)
        self.assertEqual(self.wallet.balance(self.b)["balance_paise"], 0)

    def test_idempotency_replays_result_once_and_rejects_key_reuse(self):
        self.wallet.deposit(self.a, 1000)
        first = self.wallet.transfer(self.a, self.b, 250, "transfer-1")
        replay = self.wallet.transfer(self.a, self.b, 250, "transfer-1")
        self.assertEqual(first, replay)
        self.assertEqual(self.wallet.balance(self.a)["balance_paise"], 750)
        with self.assertRaises(WalletError) as error:
            self.wallet.transfer(self.a, self.b, 251, "transfer-1")
        self.assertEqual(error.exception.status, 409)

    def test_concurrent_transfers_preserve_total_and_never_overdraw(self):
        self.wallet.deposit(self.a, 1000)
        recipients = [self.wallet.create_account()["account_id"] for _ in range(8)]
        barrier = threading.Barrier(len(recipients))

        def send(recipient):
            barrier.wait()
            try:
                self.wallet.transfer(self.a, recipient, 200)
                return True
            except WalletError as error:
                if error.status == 409:
                    return False
                raise

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(recipients)) as pool:
            outcomes = list(pool.map(send, recipients))
        balances = [self.wallet.balance(account)["balance_paise"] for account in [self.a] + recipients]
        self.assertEqual(sum(balances), 1000)
        self.assertGreaterEqual(balances[0], 0)
        self.assertEqual(sum(outcomes), 5)

    def test_balance_survives_reopening_database(self):
        self.wallet.deposit(self.a, 1234)
        reopened = Wallet(self.db_path)
        self.assertEqual(reopened.balance(self.a)["balance_paise"], 1234)


if __name__ == "__main__":
    unittest.main()
