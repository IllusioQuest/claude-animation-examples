"""Switch a built film from EEVEE to Cycles for farms that only render Cycles, keeping the EEVEE look as far
as it carries over:

- render settings: GPU, adaptive sampling + denoiser, few bounces (the look is lit and graded, not GI-heavy)
- fog boxes: EEVEE only integrates volumes up to `volumetric_end` (250 m) from the camera; Cycles would
  integrate the whole box (up to 640 m) and drown the sky. The density is multiplied by a step on the camera
  distance, so the haze ends where it ended in EEVEE.
- materials with blend_method BLEND render through their alpha in Cycles anyway; nothing to do.

    import cycles_look; cycles_look.apply(samples=128)
"""
import bpy

FOG_END = 250.0


def clip_fog(mat, end=FOG_END):
    """multiply the density feeding the Principled Volume by (view distance < end)"""
    nt = mat.node_tree
    vol = next((n for n in nt.nodes if n.type == "PRINCIPLED_VOLUME"), None)
    if vol is None or nt.nodes.get("cy_fog_clip"):
        return False
    sock = vol.inputs["Density"]
    src = sock.links[0].from_socket if sock.is_linked else None
    cam = nt.nodes.new("ShaderNodeCameraData")
    lt = nt.nodes.new("ShaderNodeMath"); lt.operation = "LESS_THAN"; lt.inputs[1].default_value = end
    nt.links.new(cam.outputs["View Distance"], lt.inputs[0])
    mul = nt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"; mul.name = "cy_fog_clip"
    if src is not None:
        nt.links.new(src, mul.inputs[0])
    else:
        mul.inputs[0].default_value = sock.default_value
    nt.links.new(lt.outputs[0], mul.inputs[1])
    nt.links.new(mul.outputs[0], sock)
    return True


def setup_scene(sc, samples=128, preview=False):
    sc.render.engine = "CYCLES"
    cy = sc.cycles
    cy.device = "GPU"
    cy.samples = samples
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.03
    cy.use_denoising = True
    try:
        cy.denoiser = "OPENIMAGEDENOISE"
        cy.denoising_use_gpu = True
    except Exception:
        pass
    cy.max_bounces = 6
    cy.diffuse_bounces = 2
    cy.glossy_bounces = 2
    cy.transmission_bounces = 4
    cy.volume_bounces = 0
    cy.transparent_max_bounces = 8
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.sample_clamp_indirect = 5.0
    cy.volume_step_rate = 4.0 if preview else 2.0
    cy.volume_max_steps = 256
    cy.use_light_tree = True
    sc.render.use_persistent_data = True


def apply(samples=128, preview=False):
    import addon_utils
    addon_utils.enable("cycles", default_set=True, persistent=True)
    for sc in bpy.data.scenes:
        setup_scene(sc, samples, preview)
    n = 0
    for m in bpy.data.materials:
        if m.use_nodes and any(nd.type == "PRINCIPLED_VOLUME" for nd in m.node_tree.nodes):
            n += clip_fog(m)
    # the GPU: CUDA/OptiX on the farm, whatever it offers
    prefs = bpy.context.preferences.addons.get("cycles")
    if prefs:
        cp = prefs.preferences
        for t in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
            try:
                cp.compute_device_type = t
                cp.get_devices()
                if any(d.type == t for d in cp.devices):
                    for d in cp.devices:
                        d.use = d.type == t
                    break
            except Exception:
                continue
    print("cycles_look: scenes", len(bpy.data.scenes), "fog materials clipped", n)
