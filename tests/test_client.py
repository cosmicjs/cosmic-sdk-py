import json
import os
import unittest
from email.message import Message
from unittest import mock
from urllib import error

from cosmicjs import Bucket, CosmicError


class Response:
    def __init__(self, body):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ClientTests(unittest.TestCase):
    def opener(self, body):
        seen = []

        def open_request(req, timeout=30):
            seen.append(req)
            return Response(body)

        open_request.seen = seen
        return open_request

    def test_find_encodes_the_query(self):
        opener = self.opener(b'{"objects":[{"id":"1"}]}')
        bucket = Bucket("my-bucket", read_key="rk", opener=opener)
        result = bucket.find({"type": "posts"}, props=["title", "slug"], limit=2)
        req = opener.seen[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertIn("/buckets/my-bucket/objects?", req.full_url)
        self.assertIn("read_key=rk", req.full_url)
        self.assertIn("query=%7B%22type%22%3A%22posts%22%7D", req.full_url)
        self.assertIn("props=title%2Cslug", req.full_url)
        self.assertIn("limit=2", req.full_url)
        self.assertEqual(result["objects"][0]["id"], "1")
        self.assertIsNone(req.get_header("Authorization"))

    def test_insert_sends_the_write_key(self):
        opener = self.opener(b'{"object":{"id":"abc"}}')
        bucket = Bucket("my-bucket", write_key="wk", opener=opener)
        created = bucket.insert_one({"title": "Hello", "type": "posts"})
        req = opener.seen[0]
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Authorization"), "Bearer wk")
        self.assertEqual(json.loads(req.data.decode())["title"], "Hello")
        self.assertEqual(created["object"]["id"], "abc")

    def test_write_requires_a_key(self):
        bucket = Bucket("my-bucket", read_key="rk", opener=self.opener(b"{}"))
        with self.assertRaises(ValueError):
            bucket.insert_one({"title": "Hello", "type": "posts"})

    def test_http_error_raises(self):
        def open_request(req, timeout=30):
            raise error.HTTPError(
                req.full_url,
                401,
                "no",
                Message(),
                _Body(b'{"message":"bad key"}'),
            )

        bucket = Bucket("my-bucket", read_key="rk", opener=open_request)
        with self.assertRaises(CosmicError) as caught:
            bucket.find({"type": "posts"})
        self.assertEqual(caught.exception.status, 401)
        self.assertEqual(caught.exception.payload["message"], "bad key")


class TokenTests(unittest.TestCase):
    def opener(self):
        seen = []

        def open_request(req, timeout=30):
            seen.append(req)
            return Response(b"{}")

        open_request.seen = seen
        return open_request

    def test_reads_send_the_token_and_no_read_key(self):
        opener = self.opener()
        Bucket("my-bucket", token="cos_abc", opener=opener).find({"type": "posts"})
        req = opener.seen[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer cos_abc")
        self.assertNotIn("read_key", req.full_url)

    def test_writes_send_the_token_without_a_write_key(self):
        opener = self.opener()
        bucket = Bucket("my-bucket", token="cos_abc", opener=opener)
        bucket.insert_one({"title": "Hello", "type": "posts"})
        bucket.update_one("abc", {"title": "Hi"})
        bucket.delete_one("abc")
        for req in opener.seen:
            self.assertEqual(req.get_header("Authorization"), "Bearer cos_abc")

    def test_token_function_is_called_for_every_request(self):
        opener = self.opener()
        tokens = iter(["cos_one", "cos_two"])
        bucket = Bucket("my-bucket", token=lambda: next(tokens), opener=opener)
        bucket.find({"type": "posts"})
        bucket.insert_one({"title": "Hello", "type": "posts"})
        self.assertEqual(
            [req.get_header("Authorization") for req in opener.seen],
            ["Bearer cos_one", "Bearer cos_two"],
        )

    def test_token_wins_over_keys_with_a_warning(self):
        opener = self.opener()
        with self.assertWarns(UserWarning):
            bucket = Bucket("my-bucket", "rk", "wk", token="cos_abc", opener=opener)
        bucket.find({"type": "posts"})
        req = opener.seen[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer cos_abc")
        self.assertNotIn("read_key", req.full_url)

    def test_empty_token_is_rejected_before_any_request(self):
        opener = self.opener()
        bucket = Bucket("my-bucket", token="", opener=opener)
        with self.assertRaises(ValueError):
            bucket.find({"type": "posts"})
        self.assertEqual(opener.seen, [])

    def test_keys_without_a_token_are_unchanged(self):
        opener = self.opener()
        bucket = Bucket("my-bucket", "rk", "wk", "https://api.example.com/v3", opener)
        bucket.find({"type": "posts"})
        bucket.insert_one({"title": "Hello", "type": "posts"})
        read, write = opener.seen
        self.assertTrue(read.full_url.startswith("https://api.example.com/v3/buckets/my-bucket/objects?read_key=rk"))
        self.assertIsNone(read.get_header("Authorization"))
        self.assertEqual(write.get_header("Authorization"), "Bearer wk")

    def test_from_env_prefers_the_token(self):
        env = {"COSMIC_BUCKET_SLUG": "my-bucket", "COSMIC_TOKEN": "cos_abc", "COSMIC_READ_KEY": "rk"}
        with mock.patch.dict(os.environ, env, clear=True):
            bucket = Bucket.from_env(opener=self.opener())
        self.assertEqual(bucket.bucket_slug, "my-bucket")
        self.assertEqual(bucket.token, "cos_abc")
        self.assertIsNone(bucket.read_key)

    def test_from_env_falls_back_to_keys(self):
        env = {"COSMIC_BUCKET_SLUG": "my-bucket", "COSMIC_READ_KEY": "rk", "COSMIC_WRITE_KEY": "wk"}
        with mock.patch.dict(os.environ, env, clear=True):
            bucket = Bucket.from_env()
        self.assertIsNone(bucket.token)
        self.assertEqual((bucket.read_key, bucket.write_key), ("rk", "wk"))

    def test_from_env_requires_a_bucket_slug(self):
        with mock.patch.dict(os.environ, {"COSMIC_TOKEN": "cos_abc"}, clear=True):
            with self.assertRaises(ValueError):
                Bucket.from_env()


class _Body:
    def __init__(self, data):
        self._data = data

    def read(self):
        return self._data

    def close(self):
        return None


if __name__ == "__main__":
    unittest.main()
