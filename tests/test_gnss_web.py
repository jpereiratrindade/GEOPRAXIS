from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask
from gnss_support import fixture, csv_file
from geopraxis.gnss.web import register


class GNSSWebTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.plan,_,_=fixture(self.base/'job')
        csv_file(self.base/'job'/'quadros'/'comparacao.csv',[dict(formato='18x18',cenario='independente')])
        app=Flask(__name__)
        def folder(name):
            if name!='job':raise ValueError('Execução inválida.')
            return self.base/'job'
        register(app,self.base,folder);self.client=app.test_client()
        self.body=dict(job='job',case='TEST',version='v1',formato='18x18',cenario='independente')

    def test_preview_export_download_and_operational_block(self):
        response=self.client.get('/api/gnss/catalog/job');self.assertEqual(response.status_code,200)
        response=self.client.post('/api/gnss/preview',json=self.body);self.assertEqual(response.status_code,200)
        self.assertEqual(response.get_json()['cells'],529)
        response=self.client.post('/api/gnss/export',json={**self.body,'operational':True})
        self.assertEqual(response.status_code,400)
        response=self.client.post('/api/gnss/export',json=self.body);self.assertEqual(response.status_code,201)
        response=self.client.get(response.get_json()['url']);self.assertEqual(response.status_code,200)
        self.assertEqual(response.mimetype,'application/zip')
        self.assertIn('PRELIMINAR_NAO_EXECUTAR',response.headers['Content-Disposition'])
        self.assertEqual(self.client.get('/api/gnss/download/bad').status_code,400)

    def test_all_with_point_raster(self):
        response=self.client.post('/api/gnss/preview',json={**self.body,'all_points':True,'terrain':self.plan.terrain})
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.get_json()['all_points'])
        self.assertEqual(response.get_json()['examples'][0]['adjustment_cm'],0)
        response=self.client.post('/api/gnss/export',json={**self.body,'all_points':True,'terrain':self.plan.terrain})
        self.assertEqual(response.status_code,201)
        self.assertEqual(response.get_json()['counts']['total'],534)
        self.assertTrue(response.get_json()['all_points'])
