# Cosmic Python SDK

Python client for the [Cosmic](https://www.cosmicjs.com) content API. It wraps object reads and writes on `https://api.cosmicjs.com/v3`. There is no dependency beyond the Python standard library.

The PyPI project named `cosmic-sdk` is unrelated. This package is `cosmicjs`.

```bash
pip install git+https://github.com/cosmicjs/cosmic-sdk-py.git
```

```python
import os
from cosmicjs import Bucket

cosmic = Bucket(
    bucket_slug=os.environ["COSMIC_BUCKET_SLUG"],
    token=os.environ["COSMIC_TOKEN"],
)

posts = cosmic.find({"type": "posts"}, props="title,slug,metadata", limit=20)
post = cosmic.find_one({"type": "posts", "slug": "hello"})
created = cosmic.insert_one({
    "title": "Hello",
    "type": "posts",
    "metadata": {"content": "Body"},
})
cosmic.update_one(created["object"]["id"], {"title": "Hello again"})
cosmic.delete_one(created["object"]["id"])
```

`find` accepts `props`, `limit`, `skip`, `depth`, `locale`, and `status`. Calls raise `CosmicError` when the API returns an HTTP error.

## Authentication

Use a project API token (`cos_...`). Create it in the Cosmic dashboard under **Project settings** → **API tokens** (project admins and managers), limited to the Bucket, the actions you need (for example `objects:read` and `objects:write`), and optionally specific Object Types. A call outside the token's scopes raises `CosmicError` with status 403 naming the missing action. See https://www.cosmicjs.com/docs/api/authentication.

`Bucket.from_env()` reads `COSMIC_BUCKET_SLUG` and `COSMIC_TOKEN`. To refresh short-lived tokens, pass a function as `token`; it is called before every request:

```python
cosmic = Bucket("my-bucket", token=lambda: token_store.current())
```

Bucket keys still work: pass `read_key` and `write_key` instead of `token`, or set `COSMIC_READ_KEY` and `COSMIC_WRITE_KEY` for `from_env()`. Without a token, writes raise `ValueError` when `write_key` is missing. When both a token and keys are set, the token is used and a warning is raised.

Media upload is not included. The upload host and the `media` form field are documented at https://www.cosmicjs.com/docs/api/media.md.

From a checkout, install the working tree and run the tests:

```bash
pip install -e .
PYTHONPATH=src python -m unittest discover -s tests
```
