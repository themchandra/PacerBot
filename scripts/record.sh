#!/usr/bin/env bash
exec python "$(dirname "$0")/../ml/data_collection/capture.py" video --continuous "$@"