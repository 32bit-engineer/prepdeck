import os

os.environ.setdefault("ALLOW_CODE_RUN", "1")  # Linux without the sandbox service (CI): the tests run their own code

os.environ.setdefault("SELF_HOST", "true")  # tests use .env-style keys; test_keys.py turns it off
