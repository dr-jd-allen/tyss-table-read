import unittest
from app.affect.semantic_router import select_contextual_affect_and_routing as route


class CueBoundaries(unittest.TestCase):
    def test_false_cues(self):
        for word in ('sharp', 'share', 'archivist', 'stranger', 'courage', 'reached',
                     'swept', 'irreverent', 'straw'):
            with self.subTest(word=word):
                self.assertEqual(route('shadowheart', word, '')['dominant_cluster'],
                                 'poised_conversational')

    def test_true_cues(self):
        for word, expected in [('Shar’s', 'solemn_reverent'), ('reverent', 'solemn_reverent'),
                               ('anger', 'anger_fury'), ('rage', 'anger_fury'),
                               ('arch', 'sardonic_wit'), ('menacing', 'menace_threat'),
                               ('raw', 'grief_vulnerable'), ('wept', 'grief_vulnerable')]:
            with self.subTest(word=word):
                self.assertEqual(route('wyll', '', word)['dominant_cluster'], expected)

    def test_narrator(self):
        self.assertEqual(route('narrator', '', 'Shadowheart whispered.')['narrator_register'],
                         'literary_measured')
        self.assertEqual(route('narrator', '', 'A shadow whispered.')['narrator_register'],
                         'tense_dread')

    def test_clipped_and_hissing_avoid_bland_neutral_and_shar(self):
        # 'sharp' must never imply Shar worship ('solemn_reverent'), while 'clipped, sharp' and 'hissing, sharp'
        # select closer non-neutral performances instead of collapsing to bland neutral.
        self.assertEqual(route('laezel', 'clipped, sharp', 'I care not for your preferences, mage.')['dominant_cluster'],
                         'sardonic_wit')
        self.assertEqual(route('shadowheart', 'clipped, sharp', 'I’ll mend.')['dominant_cluster'],
                         'sardonic_wit')
        self.assertEqual(route('shadowheart', 'hissing, sharp', 'My secrets are my own.')['dominant_cluster'],
                         'menace_threat')
        self.assertEqual(route('shadowheart', 'curtains parted', '')['dominant_cluster'],
                         'poised_conversational')

    def test_doni_nonverbal_guardrail(self):
        from app.director.director_engine import is_doni_spoken_dialogue_violation

        self.assertFalse(is_doni_spoken_dialogue_violation('DONI', '*grunts softly* Mm.'))
        self.assertTrue(is_doni_spoken_dialogue_violation('DONI', 'Follow me to the Hollow.'))

