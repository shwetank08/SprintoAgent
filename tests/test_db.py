import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db


class PoolerTests(unittest.TestCase):
    def test_supabase_session_pooler_is_switched_to_the_transaction_pooler(self):
        url = "postgresql://postgres.abc:p%40ss@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
        self.assertEqual(db.pooled_url(url),
                         "postgresql://postgres.abc:p%40ss@aws-0-ap-south-1.pooler.supabase.com:6543/postgres")

    def test_other_databases_are_left_alone(self):
        for url in ("postgresql://u:p@localhost:5432/test",
                    "postgresql://u:p@db.abc.supabase.co:5432/postgres",
                    "postgresql://u:p@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"):
            self.assertEqual(db.pooled_url(url), url)


if __name__ == "__main__":
    unittest.main()
