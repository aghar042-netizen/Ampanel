"""Shared pytest configuration.

The suite runs all modules in ONE process against ONE app instance; every
module re-creates panels and fake panel servers.  The fake HTTP servers would
otherwise accept a backlog of only 5 connections while the app's background
sync loop (started by the first importer, workers=12) and parallel UI bursts
hammer them — producing random "connection refused" flakiness late in the run.
A bigger accept backlog makes the fakes behave like a real panel daemon.
"""
from http.server import ThreadingHTTPServer

ThreadingHTTPServer.request_queue_size = 128
