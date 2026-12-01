"""Execute com: python3 -m unittest discover -s tests."""
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from web_app import app


class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'dsm.tif'
        with rasterio.open(self.path, 'w', driver='GTiff', width=4, height=4,
                           count=1, dtype='float32', crs='EPSG:3857',
                           transform=from_origin(100, 200, 1, 1), nodata=-9999) as dst:
            values = np.full((4, 4), 180, dtype='float32')
            values[0, 0] = -9999
            dst.write(values, 1)
        self.client = app.test_client()

    def post(self, endpoint, **body):
        return self.client.post('/api/viewer' + endpoint,
                                json={'path': str(self.path), **body},
                                headers={'X-Geopraxis-Client': 'web'})

    def test_preview_and_original_values(self):
        response = self.post('')
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data['image'].startswith('data:image/png;base64,'))
        self.assertEqual(data['min'], 180)
        self.assertEqual(self.post('/sample', x=102.5, y=197.5).get_json()['value'], 180)
        self.assertIsNone(self.post('/sample', x=100.5, y=199.5).get_json()['value'])
        self.assertIsNone(self.post('/sample', x=0, y=0).get_json()['value'])

    def test_invalid_band_and_path(self):
        self.assertEqual(self.post('', band=2).status_code, 400)
        self.assertEqual(self.post('', job='..', file='dsm.tif').status_code, 400)

    def test_auto_scale_uses_positive_image_range_with_diverging_palette(self):
        values = np.arange(180, 196, dtype='float32').reshape(4, 4)
        values[0, 0] = -9999
        with rasterio.open(self.path, 'r+') as dst:
            dst.write(values, 1)
        data = self.post('', palette='RdBu').get_json()
        self.assertEqual(data['scale'], 'auto')
        self.assertEqual((data['min'], data['max']), (181, 195))
        self.assertEqual(len(data['legend']['colors']), 9)
        self.assertFalse(data['legend']['zero_centered'])
        self.assertNotEqual(data['legend']['colors'][0],data['legend']['colors'][-1])
        # Não volta à faixa artificial -195 ... +195 do DSM positivo.
        import base64
        import io
        from matplotlib.image import imread
        pixels = imread(io.BytesIO(base64.b64decode(data['image'].split(',')[1])))
        valid = pixels[pixels[:, :, 3] > 0]
        self.assertGreater(float(np.ptp(valid[:, 0])), .4)

    def test_optional_symmetric_scale_and_invalid_mode(self):
        with rasterio.open(self.path, 'r+') as dst:
            dst.write(np.arange(-4, 12, dtype='float32').reshape(4, 4), 1)
        data = self.post('', palette='RdBu').get_json()
        self.assertEqual((data['min'], data['max']), (-4, 11))
        self.assertFalse(data['legend']['zero_centered'])
        symmetric = self.post('', palette='RdBu', scale='symmetric').get_json()
        self.assertEqual((symmetric['min'], symmetric['max']), (-11, 11))
        self.assertTrue(symmetric['legend']['zero_centered'])
        for palette in ('terrain', 'viridis', 'gray', 'RdBu'):
            other = self.post('', palette=palette).get_json()
            self.assertEqual((other['min'], other['max']), (-4, 11))
        self.assertEqual(self.post('', scale='invalid').status_code, 400)

    def test_percentile_scale_is_explicit_and_constant_raster_is_valid(self):
        data = self.post('', scale='percentile').get_json()
        self.assertEqual((data['min'], data['max']), (180, 180))
        self.assertEqual(data['scale'], 'percentile')
        self.assertTrue(data['legend']['constant'])
        self.assertEqual(data['legend']['colors'][0],data['legend']['colors'][-1])

    def test_vector(self):
        vector = Path(self.temp.name) / 'plots.geojson'
        vector.write_text('{"type":"FeatureCollection","features":[]}')
        response = self.post('', path=str(vector))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['kind'], 'vector')
