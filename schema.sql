CREATE OR REPLACE FUNCTION similarity(a real[],b real[]) RETURNS double precision
LANGUAGE SQL IMMUTABLE AS 'SELECT sum(x*y) FROM unnest(a,b) AS t(x,y)';
CREATE TABLE IF NOT EXISTS docs(
 id text, ver int, chunk int, scope text, tenant text, kind text, title text,
 body text, active bool, embedding real[], PRIMARY KEY(id,ver,chunk));
CREATE TABLE IF NOT EXISTS facts(
 ns text, owner_id text, k text, ver int, val text, deleted bool,
 PRIMARY KEY(ns,owner_id,k));
CREATE TABLE IF NOT EXISTS vectors(
 ns text, owner_id text, k text, ver int, embedding real[],
 PRIMARY KEY(ns,owner_id,k,ver));
CREATE TABLE IF NOT EXISTS requests(
 rid text PRIMARY KEY, ns text, owner_id text, sid text, ik text, digest text,
 state text, config text, trace jsonb, started timestamptz DEFAULT now(),
 UNIQUE(ns,owner_id,ik));
CREATE TABLE IF NOT EXISTS messages(
 rid text REFERENCES requests, question text, answer text, PRIMARY KEY(rid));
CREATE TABLE IF NOT EXISTS proposals(
 pid text PRIMARY KEY, ns text, owner_id text, sid text, payload jsonb, active bool);
CREATE TABLE IF NOT EXISTS tickets(
 ns text, tid text, pid text, payload jsonb, PRIMARY KEY(ns,tid), UNIQUE(ns,pid));
