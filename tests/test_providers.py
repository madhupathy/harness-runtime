import json
import unittest
from unittest.mock import Mock
from harness_runtime.providers import OpenAICompatible, _NoRedirect


class Tests(unittest.TestCase):
    def test_insecure_endpoint(self):
        with self.assertRaises(ValueError):OpenAICompatible('http://example.invalid/v1','m')
        with self.assertRaises(ValueError):OpenAICompatible('https:///v1','m')

    def test_redirect_disabled(self):
        self.assertIsNone(_NoRedirect().redirect_request(None,None,None,None,None,None))

    def test_usage_from_response(self):
        provider=OpenAICompatible('https://example.invalid/v1','m','synthetic-key')
        response=Mock()
        response.__enter__=Mock(return_value=response)
        response.__exit__=Mock(return_value=False)
        response.read.return_value=json.dumps({'choices':[{'message':{'content':'ok'}}],'usage':{'prompt_tokens':12,'completion_tokens':3}}).encode()
        provider.opener=Mock()
        provider.opener.open.return_value=response
        turn=provider.complete([{'role':'user','content':'fixture'}],[])
        self.assertEqual((turn.text,turn.input_tokens,turn.output_tokens),('ok',12,3))
        self.assertNotIn(b'synthetic-key',provider.opener.open.call_args.args[0].data)

    def test_oversized_response(self):
        provider=OpenAICompatible('https://example.invalid/v1','m')
        response=Mock()
        response.__enter__=Mock(return_value=response)
        response.__exit__=Mock(return_value=False)
        response.read.return_value=b'x'*4_000_001
        provider.opener=Mock()
        provider.opener.open.return_value=response
        with self.assertRaises(ValueError):provider.complete([],[])
