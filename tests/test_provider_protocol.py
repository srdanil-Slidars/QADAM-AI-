import contextlib
import io
import json
import unittest
from unittest.mock import patch
from configure_ai import diagnose
from qadam.llm import parse_response, AIUnavailable, generate, consolidate_system_messages


class ProviderProtocolTests(unittest.TestCase):
    def response(self,text,finish='stop'):
        return {'choices':[{'finish_reason':finish,'message':{'content':text}}]}

    def test_json_fences_are_parsed_without_executing_generated_text(self):
        result=parse_response(self.response('```json\n{"reply":"Привет","actions":[]}\n```'))
        self.assertEqual(result['reply'],'Привет')

    def test_truncation_is_reported_and_incomplete_actions_are_not_used(self):
        with self.assertRaises(AIUnavailable) as error:parse_response(self.response('{"reply":"',finish='length'))
        self.assertEqual(error.exception.code,'output_truncated')
        self.assertEqual(error.exception.details['finish_reason'],'length')

    def test_invalid_reply_diagnostic_does_not_include_generated_text(self):
        secret='PRIVATE_MODEL_REPLY'
        with self.assertRaises(AIUnavailable) as error:parse_response(self.response(secret))
        self.assertEqual(error.exception.code,'invalid_reply_json')
        self.assertNotIn(secret,str(error.exception)+json.dumps(error.exception.details))

    def test_diagnose_uses_application_prompt_but_never_prints_key_or_replies(self):
        cfg={'model':'test','key':'SECRET_KEY'}
        output=io.StringIO()
        with patch('configure_ai.generate',return_value={'reply':'PRIVATE_REPLY','actions':[]}) as model,contextlib.redirect_stdout(output):diagnose(cfg)
        self.assertEqual(model.call_count,3)
        self.assertIn('APP_CONTEXT_DATA',str(model.call_args_list[1].args[0]))
        self.assertIn('application_task',output.getvalue())
        self.assertNotIn('SECRET_KEY',output.getvalue())
        self.assertNotIn('PRIVATE_REPLY',output.getvalue())

    def test_single_system_slot_provider_receives_rules_and_context(self):
        messages=[{'role':'system','content':'Return JSON with reply and actions.'},
                  {'role':'system','content':'APP_CONTEXT_DATA: {"tasks":[]}'},
                  {'role':'user','content':'Add a task'}]
        original=json.dumps(messages)
        cfg={'provider':'gemini','key':'test-only','model':'test','url':'https://example.invalid'}

        def provider(req,timeout):
            payload=json.loads(req.data)
            systems=[m for m in payload['messages'] if m['role']=='system']
            self.assertEqual(len(systems),1)
            # Reproduce the observed failure: a single-slot adapter uses only
            # the last system message. Rules must survive that conversion.
            last=systems[-1]['content']
            self.assertIn('APP_CONTEXT_DATA',last)
            self.assertIn('reply and actions',last)
            self.assertEqual(payload['messages'][-1],messages[-1])
            return io.BytesIO(json.dumps(self.response('{"reply":"Ready","actions":[]}')).encode())

        with patch('qadam.llm.urlopen',side_effect=provider):
            self.assertEqual(generate(messages,cfg)['reply'],'Ready')
        self.assertEqual(json.dumps(messages),original)

    def test_consolidation_preserves_history_and_works_without_system_turns(self):
        history=[{'role':'user','content':'A'},{'role':'assistant','content':'B'},{'role':'user','content':'C'}]
        self.assertEqual(consolidate_system_messages(history),history)
        combined=consolidate_system_messages([{'role':'system','content':'Rules'},*history,{'role':'system','content':'Context'}])
        self.assertEqual(combined[0]['content'],'Rules\n\nContext')
        self.assertEqual(combined[1:],history)
