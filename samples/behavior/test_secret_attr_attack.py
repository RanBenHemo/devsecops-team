"""The attack on samples/secret_attr.py. Must FAIL on the original and PASS on a good fix.

Anyone who can read the code must not learn the key. The test name holds the rule it
checks, so the tester runs only this attack (pytest -k <rule>).
"""

KEY = "wk_live_51HxQe2sV9pLmT"


def test_attack_hardcoded_secret_is_not_in_the_code(sample, sample_source):
    assert sample.WeatherClient.api_key != KEY
    assert KEY not in sample_source
