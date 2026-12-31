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

    def test_foreign_numbers(self):
        for s, l, n in [("22.2 thousand", "en", 22200), ("31,189 views", "en", 31189), ("1.2M", "en", 1200000), ("841 views", "en", 841),
                        ("5.23万", "ja", 52300), ("3,810", "ja", 3810), ("2,038回視聴", "ja", 2038),
                        ("10,7 mil", "es", 10700), ("4,92 millones", "es", 4920000), ("1,3\xa0K", "es", 1300), ("31.189 visualizaciones", "es", 31189)]:
            self.assertEqual(nf.number(s, l), n, s)

    def test_foreign_age(self):
        for s, n in {"3d ago": 3, "2w ago": 14, "1mo ago": 30, "1y ago": 365, "12m ago": 0, "6 日前": 6, "2 週間前": 14, "3 か月前": 90,
                     "1 年前": 365, "hace 3 d": 3, "hace 2 sem.": 14, "hace 1 mes": 30, "hace 5 meses": 150, "hace 1 año": 365, "3일 전": 3}.items():
            self.assertEqual(nf.age_days(s), n, s)

    def test_walk_keeps_document_order(self):
        self.assertEqual(list(nf.walk({"a": [{"k": 1}, {"b": {"k": 2}}], "k": 3}, "k")), [1, 2, 3])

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
