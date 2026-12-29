"""Offline checks for the face dependency failure path."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from security import liveness


class LivenessDependencyTests(unittest.TestCase):
    def test_predictor_uses_existing_face_box_path_without_caffe(self):
        class Predictor:
            def __init__(self):
                raise AssertionError('obsolete detector')

        cropper = object()
        modules = {
            'torch': SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False),
                                     device=lambda name: name),
            'src.anti_spoof_predict': SimpleNamespace(AntiSpoofPredict=Predictor),
            'src.generate_patches': SimpleNamespace(CropImage=lambda: cropper),
        }

        folder = Path.cwd()
        with patch.object(liveness, '_face_checker', None), \
                patch.dict(sys.modules, modules):
            checker, chosen_cropper, _ = liveness._get_face_checker()

        self.assertEqual(Path.cwd(), folder)
        self.assertIsInstance(checker, Predictor)
        self.assertIs(chosen_cropper, cropper)
        self.assertEqual(checker.device, 'cpu')

    def test_missing_dependency_denies_verification_without_decoding(self):
        with patch.object(liveness, '_get_face_checker', return_value=False), \
                patch.object(liveness, 'cv2') as decoder:
            result = liveness.face_liveness(b'fake camera input')

        self.assertEqual(result, (False, 0.0, 'liveness model unavailable; verification denied'))
        decoder.imdecode.assert_not_called()
