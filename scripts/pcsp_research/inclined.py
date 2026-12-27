"""夹心墙板镜像斜杆的运动学对照。长度用 mm，角度相对于板面。"""
import argparse
from dataclasses import dataclass
from math import hypot, isfinite, radians, tan


@dataclass(frozen=True)
class InclinedPair:
    angle: float
    gap: float
    slip: float

    def __post_init__(self):
        if not 0 < self.angle < 90 or not 0 < self.gap or not isfinite(self.gap):
            raise ValueError("需要正的板间净距和 0° 至 90° 之间的斜杆角度")
        if not 0 < self.slip < self.projection or not isfinite(self.projection):
            raise ValueError("滑移须为正，且不能达到受压方向杆端对齐的位置")

    @property
    def projection(self):
        return self.gap / tan(radians(self.angle))

    @property
    def compression_limit(self):
        """缩短侧恢复原长的张开量。到达该点后不再是受压杆。"""
        d = self.slip * (2 * self.projection - self.slip)
        return d / (hypot(self.gap, d ** 0.5) + self.gap)

    def projected_changes(self, opening):
        """两向杆长变化量的绝对值乘当前沿滑移方向的投影系数，单位 mm。"""
        if not 0 <= opening < self.compression_limit:
            raise ValueError("需要非负的张开量，且缩短侧仍须受压")
        h, a, s = self.gap, self.projection, self.slip
        initial = hypot(h, a)

        def change(shift):
            current = hypot(h + opening, a + shift)
            # 用平方差计算伸缩量，避免小滑移时两个近似相等的长度相减。
            delta2 = opening * (2 * h + opening) + shift * (2 * a + shift)
            return abs(delta2) / (current + initial) * (a + shift) / current

        return change(s), change(-s)

    def axial_ratio(self, opening=0.0):
        """轴向刚度相同、两向张开量相同时，受拉与受压方向的抗力比。"""
        tension, compression = self.projected_changes(opening)
        return tension / compression

    def contrast_bounds(self, tension, compression, cap, *, t_error=0, c_error=0):
        """限张开后 T−C 的两个单侧界。各工况两向附加抗力相等、非负，约束不改变有效刚度。

        甲按双向等刚度、原张开不限计算上界。乙允许两向刚度不同，原张开也须在 [0, cap]。
        误差是原荷载的绝对扰动上限，与荷载同单位。返回值不能当作预测区间或实测量。
        """
        if not all(isfinite(x) for x in (tension, compression, t_error, c_error)):
            raise ValueError("需要有限荷载和误差界")
        if not (0 < compression < tension and 0 <= t_error < tension and 0 <= c_error < compression):
            raise ValueError("需要 T > C > 0，误差界非负且小于对应荷载")
        t0, c0 = self.projected_changes(0)
        t1, c1 = self.projected_changes(cap)
        # 甲的共同刚度至多为 T/t0。乙的原附加抗力系数 c0/c1 - t0/t1 非负。
        upper = (tension + t_error) / t0 * (t1 - c1)
        lower = (tension - t_error) * t0 / t1 - (compression + c_error) * c0 / c1
        return upper, lower

    def minimum_opening(self, target):
        """仅匹配抗力比。允许同向等量的非负附加抗力，未知轴向刚度不作标定。"""
        if not isfinite(target) or target <= 1:
            raise ValueError("此反算只处理受拉组荷载大于受压组荷载的比较")
        if target <= self.axial_ratio():
            return 0.0
        lo, hi = 0.0, self.compression_limit
        # 抗力比随张开量单调增大，右端为受压分力趋于零的开区间。
        for _ in range(50):
            mid = (lo + hi) / 2
            if self.axial_ratio(mid) < target:
                lo = mid
            else:
                hi = mid
        return hi


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("angle", type=float, help="杆轴与板面夹角，度")
    ap.add_argument("gap", type=float, help="初始板间净距，mm")
    ap.add_argument("slip", type=float, help="板面方向共同滑移，mm")
    ap.add_argument("--opening", type=float, default=0.0, help="两组相同的假设张开量，mm")
    ap.add_argument("--loads", type=float, nargs=2, metavar=("T", "C"), help="同滑移受拉与受压组抗力，kN")
    ap.add_argument("--cap", type=float, help="计划对照的张开量上限，mm。与 --loads 同用")
    args = ap.parse_args()
    try:
        pair = InclinedPair(args.angle, args.gap, args.slip)
        if args.cap is not None and not args.loads:
            ap.error("--cap 需要给出基准 --loads T C")
        upper = pair.axial_ratio(args.opening)
        lines = [f"理想轴杆加等量非负抗力，张开 {args.opening:g} mm 时拉压抗力比上限 {upper:.4f}"]
        if args.loads:
            t, c = args.loads
            if not (isfinite(t) and 0 < c < t):
                raise ValueError("反算范围要求两组抗力均为正且受拉组较大")
            lower = pair.minimum_opening(t / c)
            lines += [f"输入荷载比 {t/c:.4f}，匹配该比值所需的最小共同张开量 {lower:.4f} mm",
                      "此结果依赖两向等轴向刚度、铰接及无锚固滑移假设，只是条件反算。"]
        if args.cap is not None:
            a, b = pair.contrast_bounds(t, c, args.cap)
            lines += [f"计划对照，两向张开各为 0 至 {args.cap:g} mm，比较同滑移荷载差 T−C",
                      f"等刚度模型 ≤ {a:.4f} kN，原张开亦受此限的分向刚度模型 ≥ {b:.4f} kN",
                      "各方向刚度在改变约束后保持，附加抗力同工况两向相等且非负。暂按原均值精确计算。"]
            lines.append(f"两侧各自扩展的误差须小于 {(b-a)/2:.4f} kN 才仍分开" if a < b
                         else "两界已相交，这个对照不足以区分两种解释")
        print(*lines, sep="\n")
    except ValueError as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
