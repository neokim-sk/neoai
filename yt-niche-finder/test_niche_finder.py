import argparse, unittest
import niche_finder as nf

A = argparse.Namespace(max_subs=10000, max_videos=100, hit_views=30000)


def ch(views, subs=1000, age=10, count=None):
    return dict(path="/@x", subs=subs, count=count or len(views),
                videos=[dict(id=str(i), title="가나다", views=v, age=age) for i, v in enumerate(views)])


class T(unittest.TestCase):
    def test_number(self):
        for s, n in {"조회수 821,413회": 821413, "1.28천": 1280, "82만": 820000, "조회수 1.2억회": 120000000, "없음": 0}.items():
            self.assertEqual(nf.number(s), n)

    def test_age(self):
        self.assertEqual(nf.age_days("3주 전"), 21)
        self.assertEqual(nf.age_days("2개월 전"), 60)
        self.assertIsNone(nf.age_days("조회수 3만회"))

    def test_one_hit_wonder_rejected(self):
        self.assertFalse(nf.evaluate(ch([900000] + [100] * 9), A)["ok"])

    def test_repeat_hits_pass(self):
        self.assertTrue(nf.evaluate(ch([50000] * 5 + [100] * 5), A)["ok"])

    def test_big_channel_rejected(self):
        self.assertFalse(nf.evaluate(ch([900000] * 10, subs=200000), A)["ok"])

    def test_too_new_or_old_videos_ignored(self):
        self.assertFalse(nf.evaluate(ch([50000] * 10, age=.2), A)["ok"])
        self.assertFalse(nf.evaluate(ch([50000] * 10, age=365), A)["ok"])

    def test_more_evidence_ranks_higher(self):
        self.assertGreater(nf.evaluate(ch([50000] * 20), A)["wilson"], nf.evaluate(ch([50000] * 5), A)["wilson"])


if __name__ == "__main__":
    unittest.main()
