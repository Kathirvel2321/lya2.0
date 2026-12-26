"""Offline checks for the face dependency failure path."""

import unittest
from unittest.mock import patch

from security import liveness


class LivenessDependencyTests(unittest.TestCase):
    def test_missing_dependency_denies_verification_without_decoding(self):
        with patch.object(liveness, '_get_face_checker', return_value=False), \
                patch.object(liveness, 'cv2') as decoder:
            result = liveness.face_liveness(b'fake camera input')

        self.assertEqual(result, (False, 0.0, 'liveness model unavailable; verification denied'))
        decoder.imdecode.assert_not_called()
