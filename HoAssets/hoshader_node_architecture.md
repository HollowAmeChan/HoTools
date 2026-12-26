# HoShader Blender Node Architecture

This asset file mirrors the public HoShader material contracts in Blender while
keeping provider-specific values explicit. The design is intentionally modular so
a Blender scene can use Geometry, baked textures, attributes, or a custom light
provider without rewriting the shared math groups.

## Layers

1. **Provider / surface data**. Base color, alpha, geometric and shading normals,
   view direction, light direction/color, cast visibility, AO visibility, UV and
   tangent frame are explicit sockets.
2. **Shared math**. SmoothStep, Half-Lambert, ThreeBand coordinates and weights,
   AO source composition, GGX, and hair lobe primitives.
3. **Composition**. Three-band color, rim, MatCap, and dual hair highlights.
4. **Family adapters**. Toon, Cloth, Hair, Skin, and Effect wrappers output a
   Shader socket and keep optional components parallel.

## HoShader source mapping

| HoShader source | Blender asset |
| --- | --- |
| `HoThreeBandShadow.hlsl` | `HS-LC-ThreeBandWeights`, `HS-LC-ThreeBand` |
| `HoAmbientOcclusion.hlsl` | `HS-LC-AO` |
| `HoSpecular.hlsl` | `HS-LC-GGX` |
| `HoMatCap.hlsl` | `HS-LC-MatCap` |
| `HairLighting.hlsl` | `HS-LC-HairLobe`, `HS-LC-HairDualHighlight` |
| Skin URP Rim / SSS plan | `HS-BSDF-Skin` adapter |

## Parallel algorithm policy

`HS-LC-ThreeBandWeights` exposes all three coordinates and bands. A family adapter
can add GGX, silk, hair lobes, SSS approximation, Rim, RimShade, or MatCap without
duplicating the shadow math. If a Blender scene does not have a per-light provider,
the wrappers remain usable with the static Light Direction and Light Color defaults.
