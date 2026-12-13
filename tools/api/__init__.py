# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Lazy exports for tools.api."""

if "." not in __name__:  # Legacy imports with only tools/ on sys.path.
    import os
    import sys

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _root not in sys.path:
        sys.path.insert(0, _root)

from tools import _lazy_domain

__all__ = [
    '_openapi_parser',
    'api_drift_sentinel',
    'api_fuzzer',
    'contract_validator',
    'e2e_flow_prober',
    'fuzz_payloads',
    'generate_api_matrix',
    'network_mock_shield',
    'pairwise_generator',
    'spec_drift_sentinel',
    'vcr_cassette_guard',
]

__getattr__, __dir__ = _lazy_domain(globals())
