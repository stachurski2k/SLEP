-- Uruchamiane przez obraz postgres tylko przy pierwszym starcie na pustym wolumenie.
-- Baza slep (data-collection) powstaje z POSTGRES_DB; language-learning ma własną bazę,
-- a jej tabele zakłada przy starcie language-learning-api (migracje Alembic).
CREATE DATABASE language_learning;
