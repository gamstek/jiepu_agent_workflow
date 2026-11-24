def create_app(*args, **kwargs):
    # The standalone workflow server doesn't initialize the legacy ReAct stack.
    from .app import create_app as build_app
    return build_app(*args, **kwargs)
