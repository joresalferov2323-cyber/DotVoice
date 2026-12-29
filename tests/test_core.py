import unittest
from zipformer_recognizer import contains_command,near_metrics
from adaptive_gate import AdaptiveGate
from connectivity import assess
import urllib.error
class Tests(unittest.TestCase):
    def test_phrase(self):
        phrase='\u043f\u043e\u0437\u0432\u043e\u043d\u0438\u0442\u044c \u043f\u043e\u043c\u043e\u0449\u043d\u0438\u043a\u0443'
        self.assertTrue(contains_command(phrase,{phrase}))
        self.assertTrue(contains_command('\u043f\u0440\u0438\u0432\u0435\u0442 '+phrase+' \u043f\u043e\u0436\u0430\u043b\u0443\u0439\u0441\u0442\u0430',{phrase}))
        self.assertTrue(contains_command('\u043f\u043e\u0437\u0432\u043e\u043d\u0438\u0442\u0435 \u043f\u043e\u043c\u043e\u0449\u043d\u0438\u043a\u0443',{phrase}))
        self.assertFalse(contains_command('\u043d\u0435 '+phrase,{phrase}))
        self.assertFalse(contains_command(phrase+' \u043f\u043e\u0442\u043e\u043c',{phrase}))
        self.assertFalse(contains_command('\u043f\u043e\u0437\u0432\u043e\u043d\u0438\u0442\u044c',{phrase}))
        self.assertEqual(near_metrics(phrase,{phrase}),[0,0])
    def test_noise(self):
        g=AdaptiveGate()
        self.assertFalse(any(g.update(-65) for _ in range(30)))
        for _ in range(80):g.update(-48)
        self.assertFalse(any(g.update(-48) for _ in range(10)))
        self.assertTrue(g.update(-30))
    def test_connection(self):
        class Good:
            def __enter__(self):return self
            def __exit__(self,*args):pass
        def fail(*a,**kw):raise urllib.error.URLError('fake')
        def blocked(*a,**kw):raise urllib.error.HTTPError('https://chatgpt.com/',403,'fake',None,None)
        self.assertEqual(assess(lambda *a,**kw:Good()),'reachable')
        self.assertEqual(assess(fail),'unreachable')
        self.assertEqual(assess(blocked),'http_response')
if __name__=='__main__':unittest.main()
