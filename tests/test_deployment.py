"""Deployment configuration checks; no hosted services or credentials are used."""
import os
import unittest
from unittest.mock import patch


class DatabaseConfigurationTests(unittest.TestCase):
    def builder(self):
        from app.core import database
        builder = getattr(database, 'build_database_url', None)
        self.assertIsNotNone(builder, 'Need a cloud/local database URL builder')
        return builder

    def test_neon_url_keeps_tls_parameters_and_uses_psycopg(self):
        build = self.builder()
        from app.core.config import Settings
        with patch.dict(os.environ, {}, clear=True):
            config = Settings(_env_file=None, DATABASE_URL='postgresql://fixture:fixture-password@db.invalid/neondb?sslmode=verify-full&sslrootcert=system&channel_binding=require')
        url = build(config)
        self.assertEqual(url.drivername, 'postgresql+psycopg')
        self.assertEqual(url.query['sslmode'], 'verify-full')
        self.assertEqual(url.query['sslrootcert'], 'system')
        self.assertEqual(url.query['channel_binding'], 'require')
        self.assertNotIn('fixture-password', repr(config))

    def test_existing_local_configuration_still_works(self):
        build = self.builder()
        from app.core.config import Settings
        with patch.dict(os.environ, {}, clear=True):
            config = Settings(_env_file=None, POSTGRES_USER='fixture', POSTGRES_PASSWORD='fixture-password', POSTGRES_DB='fixturedb')
        url = build(config)
        self.assertEqual((url.username, url.password, url.database, url.host), ('fixture', 'fixture-password', 'fixturedb', 'localhost'))

    def test_missing_database_configuration_fails_clearly(self):
        build = self.builder()
        from app.core.config import Settings
        with patch.dict(os.environ, {}, clear=True):
            config = Settings(_env_file=None)
        with self.assertRaisesRegex(ValueError, 'DATABASE_URL'):
            build(config)

    def test_existing_catalogue_is_not_reseeded_on_startup(self):
        from backend.scripts import seed_data
        initializer = getattr(seed_data, 'seed_if_empty', None)
        self.assertIsNotNone(initializer, 'Deployment must not run the destructive seeder on every boot')
        with patch.object(seed_data, 'SessionLocal') as session, patch.object(seed_data, 'seed_database') as seed:
            session.return_value.__enter__.return_value.scalar.side_effect = [120, 3000]
            self.assertFalse(initializer())
            seed.assert_not_called()


    def test_mcp_health_is_public_but_mcp_stays_authenticated(self):
        from starlette.testclient import TestClient
        from mcp_server.server import app
        with TestClient(app) as client:
            response = client.get('/health')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['status'], 'healthy')
            self.assertEqual(client.post('/mcp').status_code, 401)


if __name__ == '__main__':
    unittest.main()
