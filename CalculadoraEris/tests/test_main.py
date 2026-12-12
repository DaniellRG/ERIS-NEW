import unittest
import main
import os

class TestProject(unittest.TestCase):
    def test_main_file_exists(self):
        self.assertTrue(os.path.exists(f'CalculadoraEris/main.py'))

if __name__ == '__main__':
    unittest.main()