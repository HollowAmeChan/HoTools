#include <algorithm>
#include <climits>
#include <cmath>
struct Pos {
    float x, y, z;
};
struct UV {
    float u, v;
};
using c8 = unsigned char;
static inline int wrap(int s, int w) { return s < 0 ? ((s % w) + w) % w : (s < w ? s : s % w); }
static inline float sample(const c8 *p, const c8 *q, float f, float g, int c) {
    return ((1 - f) * p[c] + f * p[4 + c]) * (1 - g) + ((1 - f) * q[c] + f * q[c + 4]) * g;
}
static inline bool finite_pos(Pos p) {
    return std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z);
}
// Clip before converting to int. Finite points can project far outside the viewport.
static inline int pixel(float n, int extent) {
    return static_cast<int>(std::clamp(n, 0.f, static_cast<float>(extent - 1)));
}
extern "C" __declspec(dllexport) void paint_hoface_v1(int w, int h, int nv, int nt, int tw, int th,
                                                      const Pos *pt, const int *tri, const UV *uv,
                                                      const c8 *tex, c8 *col, float *depth,
                                                      int *tag, int cull) {
    if (!pt || !tri || !uv || !tex || !col || !depth || !tag || w <= 0 || h <= 0 || tw <= 0 ||
        th <= 0 || nv <= 0 || nt <= 0 || w > 16384 || h > 16384 || tw > 16384 || th > 16384 ||
        nt > INT_MAX / 3)
        return;
    // Image atlas has an extra column which replicates the first.
    for (int i = 0; i < nt; ++i) {
        const int *q = tri + 3 * i;
        if (q[0] < 0 || q[1] < 0 || q[2] < 0 || q[0] >= nv || q[1] >= nv || q[2] >= nv)
            continue;
        const Pos a = pt[q[0]], b = pt[q[1]], c = pt[q[2]];
        if (!finite_pos(a) || !finite_pos(b) || !finite_pos(c))
            continue;
        const float dx = b.x - a.x, dy = b.y - a.y, ex = c.x - a.x, ey = c.y - a.y,
                    det = dx * ey - dy * ex;
        if (!std::isfinite(det) || std::abs(det) < .000001f || (cull && det * cull > 0))
            continue;
        const int l = pixel(std::ceil(std::min({a.x, b.x, c.x})), w),
                  r = pixel(std::floor(std::max({a.x, b.x, c.x})), w);
        const int t = pixel(std::ceil(std::min({a.y, b.y, c.y})), h),
                  e = pixel(std::floor(std::max({a.y, b.y, c.y})), h);
        if (t > e || l > r)
            continue;
        const float bx = ey / det, by = -ex / det, cx = -dy / det, cy = dx / det;
        const UV ua = uv[i * 3], ub = uv[i * 3 + 1], uc = uv[i * 3 + 2];
        for (int y = t; y <= e; ++y)
            for (int x = l; x <= r; ++x) {
                const float mb = (x - a.x) * bx + (y - a.y) * by,
                            mc = (x - a.x) * cx + (y - a.y) * cy;
                if (mb < -.000008f || mc < -.000008f || mb + mc > 1.000008f)
                    continue;
                float z = a.z + mb * (b.z - a.z) + mc * (c.z - a.z);
                int n = y * w + x;
                if (!std::isfinite(z) || z <= depth[n])
                    continue;
                float u = (ua.u + mb * (ub.u - ua.u) + mc * (uc.u - ua.u)) * tw - .5f;
                float v = (1.f - ua.v - mb * (ub.v - ua.v) - mc * (uc.v - ua.v)) * th - .5f;
                if (!(std::abs(u) < 1e9f && std::abs(v) < 1e9f))
                    continue;
                int u0 = (int)std::floor(u), v0 = (int)std::floor(v);
                float f = u - u0, g = v - v0;
                int tx = wrap(u0, tw);
                const c8 *p = tex + 4 * (wrap(v0, th) * (tw + 1) + tx),
                         *s = tex + 4 * (wrap(v0 + 1, th) * (tw + 1) + tx);
                if (sample(p, s, f, g, 3) < 93.f)
                    continue;
                for (int k = 0; k < 3; ++k)
                    col[n * 3 + k] = (c8)(.5f + sample(p, s, f, g, k));
                depth[n] = z;
                tag[n] = i;
            }
    }
}
