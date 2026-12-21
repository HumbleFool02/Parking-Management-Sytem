import pytest

from parkezy import create_app
from parkezy.cli import seed
from parkezy.config import TestConfig
from parkezy.extensions import db


@pytest.fixture
def app():
    app = create_app(TestConfig)
    with app.app_context():
        seed(slot_count=4, password="secret1")
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, username, password="secret1"):
    return client.post("/login", data={"username": username, "password": password})


@pytest.fixture
def operator(client):
    login(client, "operator")
    return client


@pytest.fixture
def driver(client):
    login(client, "driver")
    return client
