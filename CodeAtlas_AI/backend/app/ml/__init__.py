"""ML utilities for GitScope.

This package provides lightweight, local analysis helpers:
- feature extraction from source files
- file/role classification
- anomaly detection
- similarity search

The implementations are dependency-light so the app runs in a fresh venv.
When trained model artifacts exist in `ml_models/`, classifiers can load them.
"""
