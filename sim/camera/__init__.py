"""The camera fix: lamp-lit stereo rendering, ShadowNav rim detection, ShadowNav's particle filter,
and crater sightings, behind CameraNav (docs/handoffs.md "Navigation: what the sortie calls").

    from sim.camera import CameraNav
"""


def __getattr__(name):
    if name == "CameraNav":
        from sim.camera.nav import CameraNav
        return CameraNav
    raise AttributeError(name)
