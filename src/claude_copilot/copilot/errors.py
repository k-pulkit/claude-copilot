"""Readable errors for calls to GitHub: a short line instead of LiteLLM's traceback."""
import logging
import sys
from contextlib import contextmanager

import click


def explain(e: BaseException) -> str:
    """One readable line for a failed call to GitHub, with a fix for certificate failures."""
    chain, seen = [], e
    while seen is not None and len(chain) < 10:
        chain.append(f"{type(seen).__name__}: {seen}")
        seen = seen.__cause__ or seen.__context__
    text = " | ".join(chain)
    if "CERTIFICATE_VERIFY_FAILED" not in text:
        return chain[-1]
    if "not marked critical" in text and sys.version_info >= (3, 13):  # 3.13's strict X.509 check
        return ("certificate check failed: Python 3.13 rejects the certificate of a network proxy "
                "(common on company networks). Reinstall on Python 3.12, which this tool is pinned "
                "to: uv tool install --reinstall --python 3.12 <the same source>")
    return ("certificate check failed: something on your network presents a certificate Python "
            "doesn't trust (often a company proxy). Set ca_bundle in profiles.yaml to your "
            "company's CA bundle file and try again.")


@contextmanager
def github_errors(what: str):
    """Turn a failed call to GitHub into a short message instead of LiteLLM's traceback."""
    logging.getLogger("LiteLLM").setLevel(logging.CRITICAL)  # LiteLLM logs the traceback itself
    try:
        yield
    except click.ClickException:
        raise
    except Exception as e:
        raise click.ClickException(f"{what}: {explain(e)}") from None
