import json
import threading
from django.test import SimpleTestCase, TestCase, RequestFactory
from zhibiao.views.write_pause import _pause_event, _mark_pause, _clear_pause, _is_paused


class TestPauseRegistry(SimpleTestCase):
    def test_pause_event_creates_and_returns(self):
        ev1 = _pause_event(123)
        ev2 = _pause_event(123)
        self.assertIs(ev1, ev2)
        self.assertIsInstance(ev1, threading.Event)
        self.assertFalse(ev1.is_set())

    def test_mark_and_check(self):
        self.assertFalse(_is_paused(456))
        _mark_pause(456)
        self.assertTrue(_is_paused(456))
        self.assertTrue(_pause_event(456).is_set())

    def test_clear_pause(self):
        _mark_pause(789)
        self.assertTrue(_is_paused(789))
        _clear_pause(789)
        self.assertFalse(_is_paused(789))

    def test_is_paused_false_for_unknown(self):
        self.assertFalse(_is_paused(999999))


class TestPauseWriteEndpoint(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_pause_endpoint_marks_pause(self):
        from zhibiao.views.write_full_content import PauseWrite
        from zhibiao.views.write_pause import _is_paused, _clear_pause

        request = self.factory.post('/api/writecontent/pause/',
            data=json.dumps({'task_id': 100}), content_type='application/json')
        response = PauseWrite().post(request)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(_is_paused(100))
        _clear_pause(100)

    def test_pause_endpoint_missing_task_id(self):
        from zhibiao.views.write_full_content import PauseWrite

        request = self.factory.post('/api/writecontent/pause/',
            data=json.dumps({}), content_type='application/json')
        response = PauseWrite().post(request)
        self.assertEqual(response.status_code, 400)
