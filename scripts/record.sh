#!/usr/bin/env bash
exec python3 "$(dirname "$0")/../ml/data_collection/capture.py" video --continuous "$@"
