# Copyright © 2025 Province of British Columbia
#
# Licensed under the BSD 3 Clause License, (the "License");
# you may not use this file except in compliance with the License.
# The template for the license can be found here
#    https://opensource.org/license/bsd-3-clause/
"""Tests for PostgreSQL connection configuration."""

import runpy

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from namex_solr_api import config


@pytest.mark.parametrize("config_name", ["Config", "MigrationConfig"])
@pytest.mark.parametrize("socket_dir", ["/cloudsql/example:region:instance", "/cloudsql/example:region:instance/"])
def test_unix_socket_uses_pg8000(monkeypatch, config_name, socket_dir):
    monkeypatch.setenv("DATABASE_INSTANCE_CONNECTION_NAME", "")
    monkeypatch.setenv("DATABASE_UNIX_SOCKET", socket_dir)
    monkeypatch.setenv("DATABASE_USERNAME", "user")
    monkeypatch.setenv("DATABASE_PASSWORD", "p@ss/word")
    monkeypatch.setenv("DATABASE_NAME", "testdb")

    settings = runpy.run_path(config.__file__)[config_name]
    engine = create_engine(settings.SQLALCHEMY_DATABASE_URI)
    _, kwargs = engine.dialect.create_connect_args(engine.url)

    assert engine.driver == "pg8000"
    assert kwargs["unix_sock"] == "/cloudsql/example:region:instance/.s.PGSQL.5432"
    assert kwargs["password"] == "p@ss/word"
    assert make_url(engine.url.render_as_string(hide_password=False)) == engine.url


@pytest.mark.parametrize("config_name", ["Config", "MigrationConfig"])
def test_tcp_uses_pg8000(monkeypatch, config_name):
    monkeypatch.setenv("DATABASE_INSTANCE_CONNECTION_NAME", "")
    monkeypatch.setenv("DATABASE_UNIX_SOCKET", "")
    monkeypatch.setenv("DATABASE_HOST", "localhost")
    monkeypatch.setenv("DATABASE_PORT", "5433")

    settings = runpy.run_path(config.__file__)[config_name]
    engine = create_engine(settings.SQLALCHEMY_DATABASE_URI)
    _, kwargs = engine.dialect.create_connect_args(engine.url)

    assert engine.driver == "pg8000"
    assert kwargs["host"] == "localhost"
    assert kwargs["port"] == 5433
    assert "unix_sock" not in kwargs


@pytest.mark.parametrize("config_name", ["Config", "MigrationConfig"])
def test_cloud_sql_connector_takes_precedence_over_socket(monkeypatch, config_name):
    monkeypatch.setenv("DATABASE_INSTANCE_CONNECTION_NAME", "project:region:instance")
    monkeypatch.setenv("DATABASE_UNIX_SOCKET", "/cloudsql/example:region:instance")

    settings = runpy.run_path(config.__file__)[config_name]
    assert settings.SQLALCHEMY_DATABASE_URI == "postgresql+pg8000://"
