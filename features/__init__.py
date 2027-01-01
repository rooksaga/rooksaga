"""One folder for each feature. core/extensions.py finds them."""


def load_tests(loader, tests, pattern):
    """The quick tests stop here. A feature needs the libraries of the program, which they do without."""
    return tests
