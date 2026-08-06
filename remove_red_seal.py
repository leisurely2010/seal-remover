#!/usr/bin/env python3
"""
红色印章去除工具
===============
去除图片中的红色印章/红色水印，同时保留印章下方被覆盖的文字（如学号等）。

原理：
  1. 检测红色区域（R 明显高于 G 和 B 的像素）
  2. 检测黑色文字（全通道都暗的像素）→ 完全保护
  3. 对红色区域的非文字像素：用 G 通道重建，移除红色偏色，并提亮到接近白色
  4. 带边缘羽化的平滑混合

用法：
  python remove_red_seal.py <输入图片路径> [输出图片路径] [参数...]

参数说明见 README.md，或运行 --help 查看。
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

CONFIG_DIR = Path.home() / ".hermes"
CONFIG_FILE = CONFIG_DIR / "seal_params.json"

# 硬编码默认参数
DEFAULT_PARAMS = {
    "red_threshold": 5,
    "dark_threshold": 60,
    "morph_close": 3,
    "morph_dilate": 0,
    "kernel_size": 5,
    "feather": 7,
    "boost_cap": 5.0,
    "boost_mid": 1.2,
}


def load_image(path: str) -> np.ndarray:
    """读取图片，支持中文路径"""
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raw = np.fromfile(path, dtype=np.uint8)
        img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"无法读取图片: {path}")
    return img


def save_image(path: str, img: np.ndarray):
    """保存图片，支持中文路径"""
    ext = Path(path).suffix
    success = cv2.imwrite(path, img)
    if not success:
        cv2.imencode(ext, img)[1].tofile(path)


def analyze_seal(img: np.ndarray) -> dict:
    """分析图片中的红色印章特征，返回统计信息"""
    B = img[:, :, 0].astype(float)
    G = img[:, :, 1].astype(float)
    R = img[:, :, 2].astype(float)

    redness = R - np.maximum(G, B)

    info = {
        "width": img.shape[1],
        "height": img.shape[0],
        "total_pixels": img.shape[0] * img.shape[1],
    }

    for th in [5, 10, 20, 30, 50]:
        n = (redness > th).sum()
        info[f"red>{th}"] = n

    if (redness > 10).sum() > 0:
        ys, xs = np.where(redness > 10)
        cy, cx = ys[len(ys) // 2], xs[len(xs) // 2]
        r = 20
        y1, y2 = max(0, cy - r), min(img.shape[0], cy + r)
        x1, x2 = max(0, cx - r), min(img.shape[1], cx + r)
        center = img[y1:y2, x1:x2]
        info["center"] = (cx, cy)
        info["center_R"] = center[:, :, 2].mean()
        info["center_G"] = center[:, :, 1].mean()
        info["center_B"] = center[:, :, 0].mean()
        # 最红像素
        rmax = redness.max()
        ry, rx = np.where(redness == rmax)
        info["max_redness"] = rmax
        info["max_red_pixel_BGR"] = (
            img[ry[0], rx[0], 0],
            img[ry[0], rx[0], 1],
            img[ry[0], rx[0], 2],
        )
        # 背景色
        corners = [
            img[0:20, 0:20],
            img[0:20, -20:],
            img[-20:, 0:20],
            img[-20:, -20:],
        ]
        bg = np.concatenate([c.reshape(-1, 3) for c in corners])
        info["bg_B"] = bg[:, 0].mean()
        info["bg_G"] = bg[:, 1].mean()
        info["bg_R"] = bg[:, 2].mean()
        # 印章区域大小
        info["seal_x1"], info["seal_y1"] = xs.min(), ys.min()
        info["seal_x2"], info["seal_y2"] = xs.max() + 1, ys.max() + 1

    return info


def print_analysis(info: dict):
    """打印分析结果"""
    print(f"图片尺寸: {info['width']} x {info['height']}")
    print(f"总像素:   {info['total_pixels']}")
    print()
    print("红色像素统计 (R - max(G,B) > 阈值):")
    for th in [5, 10, 20, 30, 50]:
        key = f"red>{th}"
        if key in info:
            pct = info[key] / info["total_pixels"] * 100
            bar = "#" * max(1, int(pct * 5))
            print(f"  >{th:2d}:  {info[key]:6d}  ({pct:5.2f}%)  {bar}")

    if "center" in info:
        print(f"\n印章中心: ({info['center'][0]}, {info['center'][1]})")
        print(f"中心区域平均 BGR: ({info['center_B']:.0f}, {info['center_G']:.0f}, {info['center_R']:.0f})")
        print(f"最红像素 BGR:     ({info['max_red_pixel_BGR'][0]}, {info['max_red_pixel_BGR'][1]}, {info['max_red_pixel_BGR'][2]})")
        print(f"最大红度:         {info['max_redness']:.0f}")
        print(f"背景 BGR:         ({info['bg_B']:.0f}, {info['bg_G']:.0f}, {info['bg_R']:.0f})")
        print(f"印章范围:         [{info['seal_x1']},{info['seal_y1']}] -> [{info['seal_x2']},{info['seal_y2']}]")

    print()
    print("建议参数:")

    max_red = info.get("max_redness", 0)
    center_r = info.get("center_R", 0)
    center_g = info.get("center_G", 0)
    red_pct_10 = info.get("red>10", 0) / info["total_pixels"] * 100
    r_diff = center_r - center_g if center_g > 0 else 0

    # 先判断印章类型
    if max_red > 100 and red_pct_10 < 1.0:
        # 亮红色但像素很少 → 细笔划印章
        print("  • 类型: 细笔划亮红印章（印章文字/线条图案）")
        print("  • 推荐: -e 2 -k 3 -c 1 --boost-mid 1.3")
    elif r_diff < 25:
        # 红度差异小 → 淡色印章
        print("  • 类型: 淡色半透明印章（学籍卡/证明文件）")
        print("  • 推荐: 默认参数即可")
        print("  • 如残留灰色较重: -b 6.0 -m 1.3")
    elif max_red > 100:
        # 鲜艳但面积大 → 大面积鲜红印章
        print("  • 类型: 大面积鲜红印章")
        print("  • 推荐: 默认参数即可")
    else:
        # 中等红色
        print("  • 类型: 中等红色印章")
        print("  • 推荐: -r 3 -c 2")


def auto_params(info: dict) -> dict:
    """根据分析结果自动确定最优参数，返回参数字典"""
    max_red = info.get("max_redness", 0)
    center_r = info.get("center_R", 0)
    center_g = info.get("center_G", 0)
    red_pct_10 = info.get("red>10", 0) / info["total_pixels"] * 100
    r_diff = center_r - center_g if center_g > 0 else 0

    params = DEFAULT_PARAMS.copy()

    if max_red > 100 and red_pct_10 < 1.0:
        # 细笔划亮红印章
        params.update({
            "red_threshold": 8, "dark_threshold": 40,
            "morph_close": 1, "morph_dilate": 2, "kernel_size": 3,
            "boost_mid": 1.3,
        })
        params["_type"] = "细笔划亮红印章"
    elif r_diff < 25:
        # 淡色半透明印章
        params["_type"] = "淡色半透明印章"
    elif max_red > 100:
        # 大面积鲜红印章
        params["_type"] = "大面积鲜红印章"
    else:
        # 中等红色
        params.update({"red_threshold": 3, "morph_close": 2})
        params["_type"] = "中等红色印章"

    return params


def load_params() -> dict:
    """加载已保存的参数，无保存文件则返回默认"""
    if CONFIG_FILE.exists():
        try:
            saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            # 合并：保存的值覆盖默认值
            params = DEFAULT_PARAMS.copy()
            params.update(saved)
            return params
        except (json.JSONDecodeError, KeyError):
            pass
    return DEFAULT_PARAMS.copy()


def save_params(params: dict):
    """保存参数到配置文件"""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(params, ensure_ascii=False, indent=2), encoding="utf-8")


def reset_params():
    """删除已保存的参数，恢复默认"""
    if CONFIG_FILE.exists():
        CONFIG_FILE.unlink()
        return True
    return False


def print_loaded_params(params: dict):
    """打印当前生效的参数"""
    seal_type = params.pop("_type", "未知")
    print(f"当前印章类型: {seal_type}")
    print(f"当前参数: ", end="")
    args = []
    short = {"red_threshold": "-r", "dark_threshold": "-d", "morph_close": "-c",
             "morph_dilate": "-e", "kernel_size": "-k", "feather": "-f",
             "boost_cap": "-b", "boost_mid": "-m"}
    for k, v in params.items():
        if k.startswith("_"):
            continue
        if v != DEFAULT_PARAMS.get(k):
            args.append(f"{short.get(k, '--'+k)} {v}")
    if args:
        print(" ".join(args))
    else:
        print("(使用默认)")
    params["_type"] = seal_type  # restore


def remove_red_seal(
    img: np.ndarray,
    red_threshold: int = 5,
    dark_threshold: int = 60,
    morph_close: int = 3,
    morph_dilate: int = 0,
    kernel_size: int = 5,
    feather: int = 7,
    boost_cap: float = 5.0,
    boost_mid: float = 1.2,
) -> np.ndarray:
    """
    去除红色印章的核心算法

    Args:
        img:             BGR 格式图片 (H,W,3) uint8
        red_threshold:   R - max(G,B) > 此值判定为红色印章像素 (默认5)
        dark_threshold:  max(R,G,B) < 此值判定为文字像素，受保护不被修改 (默认60)
        morph_close:     形态学闭合迭代次数，连接碎片/填充小孔 (默认3, 0=跳过)
        morph_dilate:    形态学膨胀迭代次数，连接细笔划印章 (默认0, 用于印章文字/线条)
        kernel_size:     形态学核大小 (默认5)
        feather:         边缘羽化高斯核大小 (默认7)
        boost_cap:       亮度提升上限倍数 (默认5.0, 越大印章区域越白)
        boost_mid:       中间灰度二次提亮系数 (默认1.2, 1.0=不额外提亮)
    """
    result = img.copy().astype(np.float32)
    B, G, R = result[:, :, 0], result[:, :, 1], result[:, :, 2]

    # --- 1. 红色区域检测 ---
    redness = R - np.maximum(G, B)
    red_mask_raw = (redness > red_threshold).astype(np.uint8) * 255

    # 形态学操作
    if kernel_size > 0:
        kernel = np.ones((kernel_size, kernel_size), np.uint8)
        if morph_close > 0:
            red_mask_raw = cv2.morphologyEx(
                red_mask_raw, cv2.MORPH_CLOSE, kernel, iterations=morph_close
            )
        if morph_dilate > 0:
            red_mask_raw = cv2.dilate(red_mask_raw, kernel, iterations=morph_dilate)

    # 边缘羽化（高斯模糊）
    if feather > 0:
        red_mask = cv2.GaussianBlur(
            red_mask_raw.astype(np.float32) / 255.0,
            (feather | 1, feather | 1),  # 确保奇数
            0,
        )
    else:
        red_mask = red_mask_raw.astype(np.float32) / 255.0

    # --- 2. 文字检测与保护 ---
    max_rgb = np.maximum(np.maximum(R, G), B)
    text_mask = (max_rgb < dark_threshold).astype(np.float32)

    # --- 3. 印章区域 = 红色区域 - 文字区域 ---
    seal_no_text = red_mask * (1.0 - text_mask)

    # --- 4. 印章区域处理：用 G 通道替换所有通道（去红变灰），再提亮 ---
    gray_base = G  # G 通道受红色影响最小
    boost = np.clip(255.0 / np.maximum(gray_base, 1), 1.0, boost_cap)
    gray_boosted = np.clip(gray_base * boost, 0, 255)

    # 二次提亮：将中间灰色进一步向白色靠拢
    if boost_mid != 1.0:
        mid_gray = (gray_boosted > 80) & (gray_boosted < 250)
        gray_boosted[mid_gray] = np.clip(gray_boosted[mid_gray] * boost_mid, 0, 255)

    # --- 5. 带羽化的平滑混合 ---
    blend = seal_no_text
    result[:, :, 2] = (1 - blend) * R + blend * gray_boosted  # R
    result[:, :, 1] = (1 - blend) * G + blend * gray_boosted  # G
    result[:, :, 0] = (1 - blend) * B + blend * gray_boosted  # B

    return np.clip(result, 0, 255).astype(np.uint8)


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}


def find_images(root: Path) -> list[Path]:
    """递归找出目录下所有图片文件"""
    images = []
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in IMAGE_EXTS:
            images.append(path)
    images.sort()
    return images


def process_single(img_path: Path, output_path: Path, params: dict) -> bool:
    """处理单张图片，返回是否成功"""
    try:
        print(f"  -> {output_path}")
        img = load_image(str(img_path))
        result = remove_red_seal(
            img,
            red_threshold=params["red_threshold"],
            dark_threshold=params["dark_threshold"],
            morph_close=params["morph_close"],
            morph_dilate=params["morph_dilate"],
            kernel_size=params["kernel_size"],
            feather=params["feather"],
            boost_cap=params["boost_cap"],
            boost_mid=params["boost_mid"],
        )
        save_image(str(output_path), result)
        return True
    except Exception as e:
        print(f"  !! 失败: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="去除图片中的红色印章，保留印章下方文字",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 提交印章样例，自动分析并保存参数（后续处理都用此参数）
  python remove_red_seal.py --sample seal_sample.jpg

  # 查看当前保存的参数
  python remove_red_seal.py --show-params

  # 恢复默认参数
  python remove_red_seal.py --reset

  # 正常处理（使用已保存的参数，如无则用默认）
  python remove_red_seal.py image.jpg

  # 正常处理 + 手动覆盖部分参数
  python remove_red_seal.py image.jpg -b 6.0 -m 1.3

  # 批量处理整个目录（递归）
  python remove_red_seal.py --dir ./photos

  # 批量处理 + 指定输出目录
  python remove_red_seal.py --dir ./photos -O ./cleaned
        """,
    )

    # 模式选择
    mode = parser.add_argument_group("模式（选其一或不选=正常处理）")
    mode.add_argument(
        "--sample", "-s", metavar="IMAGE",
        help="提交印章样例：分析 IMAGE 的印章特征，自动确定最优参数并保存。后续处理无需再指定参数",
    )
    mode.add_argument(
        "--reset", action="store_true",
        help="清除已保存的参数，恢复为默认值",
    )
    mode.add_argument(
        "--show-params", action="store_true",
        help="显示当前已保存的参数和印章类型",
    )

    parser.add_argument("input", nargs="?", help="输入图片路径 (--sample/--show-params/--reset 模式下可选)")
    parser.add_argument("output", nargs="?", help="输出图片路径 (默认: 输入文件名_cleaned.扩展名)")

    # 批量处理
    batch = parser.add_argument_group("批量处理")
    batch.add_argument("--dir", "-D", metavar="DIR",
                       help="批量模式：递归处理 DIR 下所有图片")
    batch.add_argument("--output-dir", "-O", metavar="DIR",
                       help="批量模式下输出目录 (默认: 在原图同目录生成 _cleaned 文件)")

    # 分析模式
    parser.add_argument(
        "--analyze", "-a", action="store_true",
        help="分析印章特征并给出建议参数（不处理图片，不保存参数）",
    )

    # 检测参数
    det = parser.add_argument_group("检测参数（可覆盖已保存的参数）")
    det.add_argument("--red-threshold", "-r", type=int, default=None,
                     help="红色检测阈值。R-max(G,B) 超过此值判定为红色。越小越激进")
    det.add_argument("--dark-threshold", "-d", type=int, default=None,
                     help="文字保护阈值。max(R,G,B) 低于此值的像素受保护不修改")

    # 形态学参数
    morph = parser.add_argument_group("形态学参数（连接印章碎片）")
    morph.add_argument("--morph-close", "-c", type=int, default=None,
                       help="形态学闭合迭代次数。连接邻近碎片、填充小孔。0=跳过")
    morph.add_argument("--morph-dilate", "-e", type=int, default=None,
                       help="形态学膨胀迭代次数。用于连接细笔划印章碎片。0=跳过")
    morph.add_argument("--kernel-size", "-k", type=int, default=None,
                       help="形态学核大小。控制膨胀/闭合的半径")
    morph.add_argument("--feather", "-f", type=int, default=None,
                       help="边缘羽化半径。越大过渡越平滑，0=不羽化")

    # 亮度参数
    bright = parser.add_argument_group("亮度参数（控制印章区域白度）")
    bright.add_argument("--boost-cap", "-b", type=float, default=None,
                        help="亮度提升上限倍数。越大印章区域越白。范围 2.0~8.0")
    bright.add_argument("--boost-mid", "-m", type=float, default=None,
                        help="中间灰度二次提亮系数。1.0=不额外提亮")

    args = parser.parse_args()

    # ──── --reset: 清除参数 ────
    if args.reset:
        if reset_params():
            print("已清除保存的参数，恢复为默认值。")
        else:
            print("没有已保存的参数（已经在用默认值）。")
        if not args.input:
            return

    # ──── --show-params: 显示参数 ────
    if args.show_params:
        params = load_params()
        print_loaded_params(params)
        if not args.input and not args.sample:
            return

    # ──── --sample: 提交样例 ────
    if args.sample:
        print(f"分析印章样例: {args.sample}")
        img = load_image(args.sample)
        info = analyze_seal(img)
        print_analysis(info)
        params = auto_params(info)
        save_params(params)
        print(f"\n参数已保存到: {CONFIG_FILE}")
        print_loaded_params(params.copy())
        if not args.input:
            return

    # ──── 正常处理：需要 input 或 --dir ────
    if not args.input and not args.dir:
        parser.error("请提供输入图片路径，或使用 --dir / --sample / --show-params / --reset")

    # 加载已保存的参数作为默认
    saved = load_params()
    has_saved = CONFIG_FILE.exists()

    # 合并：CLI 显式参数 > 已保存参数 > 硬编码默认
    param_names = ["red_threshold", "dark_threshold", "morph_close", "morph_dilate",
                   "kernel_size", "feather", "boost_cap", "boost_mid"]
    final = {}
    for p in param_names:
        cli_val = getattr(args, p, None)
        if cli_val is not None:
            final[p] = cli_val
        elif has_saved and p in saved:
            final[p] = saved[p]
        else:
            final[p] = DEFAULT_PARAMS[p]

    # ──── 批量模式 ────
    if args.dir:
        root = Path(args.dir)
        if not root.is_dir():
            parser.error(f"目录不存在: {args.dir}")
        images = find_images(root)
        if not images:
            print(f"目录中没有找到图片: {args.dir}")
            return
        print(f"找到 {len(images)} 张图片")
        if has_saved:
            print_loaded_params(saved.copy())
        print()

        out_dir = Path(args.output_dir) if args.output_dir else None
        ok = 0
        fail = 0
        for i, img_path in enumerate(images, 1):
            print(f"[{i}/{len(images)}] {img_path}")
            if out_dir:
                out_dir.mkdir(parents=True, exist_ok=True)
                rel = img_path.relative_to(root)
                output_path = out_dir / rel.parent / f"{rel.stem}_cleaned{rel.suffix}"
                output_path.parent.mkdir(parents=True, exist_ok=True)
            else:
                output_path = img_path.parent / f"{img_path.stem}_cleaned{img_path.suffix}"
            if process_single(img_path, output_path, final):
                ok += 1
            else:
                fail += 1
        print(f"\n完成! 成功 {ok} 张, 失败 {fail} 张")
        return

    # ──── 单文件模式 ────
    # 读取图片
    print(f"读取图片: {args.input}")
    img = load_image(args.input)
    print(f"图片尺寸: {img.shape[1]}x{img.shape[0]}")

    if has_saved:
        print_loaded_params(saved.copy())

    # 分析模式
    if args.analyze:
        info = analyze_seal(img)
        print_analysis(info)
        return

    # 确定输出路径
    input_path = Path(args.input)
    if args.output:
        output_path = Path(args.output)
    else:
        output_path = input_path.parent / f"{input_path.stem}_cleaned{input_path.suffix}"

    # 处理
    process_single(input_path, output_path, final)
    print("完成!")


if __name__ == "__main__":
    main()
