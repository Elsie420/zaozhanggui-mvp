"""Synthetic catering contract; no live transport is provided."""

from .connector import MeituanConnector
from .contracts import MockTransport, fixture_context

__all__ = ['MeituanConnector', 'MockTransport', 'fixture_context']
