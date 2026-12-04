#!/usr/bin/env python3
"""Generate compatible cubic-Bezier morph paths and the final JibidyOS wordmark.

The display face is Noto Sans Bold, which is the resolved system-ui bold face on
ASQAB. All visible wordmark letters are emitted as paths, so the final glyphs
and the morph endpoints are the same geometry on every platform.

Requires fontTools (see tools/wordmark/requirements.txt).
"""
from __future__ import annotations
import argparse
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FONT = ROOT / 'tools/fonts/NotoSans-Bold.ttf'
OUTPUT = ROOT / 'assets/wordmark-morph-data.js'
SEGMENTS = 128
CURVE_STEPS = 32
LETTER_SPACING_EM = -0.078
TOKEN = re.compile(r'[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?')


def parse_path(data: str, curve_steps: int = CURVE_STEPS):
    tokens = TOKEN.findall(data)
    contours, points = [], []
    command = None
    current = (0.0, 0.0)
    start = current
    i = 0

    def add(point):
        if not points or math.dist(points[-1], point) > 1e-7:
            points.append(point)

    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
        if command == 'M':
            x, y = map(float, tokens[i:i + 2]); i += 2
            if points:
                contours.append(points)
            points = []
            current = start = (x, y)
            add(current)
            command = 'L'
        elif command == 'L':
            x, y = map(float, tokens[i:i + 2]); i += 2
            current = (x, y); add(current)
        elif command == 'H':
            x = float(tokens[i]); i += 1
            current = (x, current[1]); add(current)
        elif command == 'V':
            y = float(tokens[i]); i += 1
            current = (current[0], y); add(current)
        elif command == 'Q':
            x1, y1, x2, y2 = map(float, tokens[i:i + 4]); i += 4
            p0 = current
            for step in range(1, curve_steps + 1):
                t = step / curve_steps; u = 1 - t
                add((u*u*p0[0] + 2*u*t*x1 + t*t*x2,
                     u*u*p0[1] + 2*u*t*y1 + t*t*y2))
            current = (x2, y2)
        elif command == 'C':
            x1, y1, x2, y2, x3, y3 = map(float, tokens[i:i + 6]); i += 6
            p0 = current
            for step in range(1, curve_steps + 1):
                t = step / curve_steps; u = 1 - t
                add((u**3*p0[0] + 3*u*u*t*x1 + 3*u*t*t*x2 + t**3*x3,
                     u**3*p0[1] + 3*u*u*t*y1 + 3*u*t*t*y2 + t**3*y3))
            current = (x3, y3)
        elif command == 'Z':
            if points:
                contours.append(points)
                points = []
            current = start
            command = None
        else:
            raise ValueError(f'Unsupported SVG path command {command!r} near {tokens[i:i+8]}')
    if points:
        contours.append(points)
    return [c for c in contours if len(c) >= 3]


def signed_area(points):
    return 0.5 * sum(points[i][0] * points[(i+1) % len(points)][1] -
                     points[(i+1) % len(points)][0] * points[i][1]
                     for i in range(len(points)))


def bounds(contours):
    points = [p for contour in contours for p in contour]
    return (min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points))


def resample(points, count):
    points = list(points)
    if len(points) > 1 and math.dist(points[0], points[-1]) < 1e-7:
        points.pop()
    lengths = [math.dist(points[i], points[(i+1) % len(points)]) for i in range(len(points))]
    perimeter = sum(lengths)
    if perimeter <= 1e-9:
        raise ValueError('Degenerate contour')
    out = []
    segment = 0
    walked = 0.0
    for k in range(count):
        target = perimeter * k / count
        while segment < len(lengths) - 1 and walked + lengths[segment] < target:
            walked += lengths[segment]
            segment += 1
        a = points[segment]
        b = points[(segment + 1) % len(points)]
        length = lengths[segment]
        t = 0 if length == 0 else (target - walked) / length
        out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def align_contour(source, target):
    # Keep winding and start points compatible to prevent the contour twisting.
    if signed_area(source) * signed_area(target) < 0:
        target = list(reversed(target))
    n = len(source)
    best_error, best = float('inf'), None
    for shift in range(n):
        candidate = target[shift:] + target[:shift]
        error = sum((source[i][0] - candidate[i][0])**2 +
                    (source[i][1] - candidate[i][1])**2 for i in range(n))
        if error < best_error:
            best_error, best = error, candidate
    return best


def catmull_rom_numbers(contours):
    numbers, counts = [], []
    for points in contours:
        n = len(points)
        counts.append(n)
        numbers.extend(points[0])
        for i in range(n):
            previous = points[(i - 1) % n]
            start = points[i]
            end = points[(i + 1) % n]
            following = points[(i + 2) % n]
            c1 = (start[0] + (end[0] - previous[0]) / 6,
                  start[1] + (end[1] - previous[1]) / 6)
            c2 = (end[0] - (following[0] - start[0]) / 6,
                  end[1] - (following[1] - start[1]) / 6)
            numbers.extend((*c1, *c2, *end))
    return [round(v, 6) for v in numbers], counts


def normalized(contours, box, flip_y=False):
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    result = []
    for contour in contours:
        mapped = []
        for x, y in contour:
            if flip_y:
                y = -y
            mapped.append(((x - x0) / width, (y - y0) / height))
        result.append(mapped)
    return result


def glyph_contours(font, glyph_name):
    glyph_set = font.getGlyphSet()
    pen = SVGPathPen(glyph_set)
    glyph_set[glyph_name].draw(pen)
    return parse_path(pen.getCommands())


def pair_kerning(font, left_name, right_name):
    if 'GPOS' not in font:
        return 0
    table = font['GPOS'].table
    feature_records = getattr(getattr(table, 'FeatureList', None), 'FeatureRecord', []) or []
    lookup_indices = []
    for record in feature_records:
        if record.FeatureTag == 'kern':
            lookup_indices.extend(record.Feature.LookupListIndex)
    total = 0
    lookups = table.LookupList.Lookup
    for index in set(lookup_indices):
        lookup = lookups[index]
        subtables = []
        if lookup.LookupType == 2:
            subtables = lookup.SubTable
        elif lookup.LookupType == 9:
            subtables = [s.ExtSubTable for s in lookup.SubTable if s.ExtensionLookupType == 2]
        for sub in subtables:
            if sub.Format == 1 and left_name in sub.Coverage.glyphs:
                pair_set = sub.PairSet[sub.Coverage.glyphs.index(left_name)]
                for record in pair_set.PairValueRecord:
                    if record.SecondGlyph == right_name and record.Value1:
                        total += record.Value1.XAdvance or 0
            elif sub.Format == 2:
                class1 = sub.ClassDef1.classDefs.get(left_name, 0)
                class2 = sub.ClassDef2.classDefs.get(right_name, 0)
                if class1 < len(sub.Class1Record):
                    records = sub.Class1Record[class1].Class2Record
                    if class2 < len(records) and records[class2].Value1:
                        total += records[class2].Value1.XAdvance or 0
    return total


def load_source(name):
    root = ET.parse(ROOT / 'assets' / name).getroot()
    x, y, width, height = map(float, root.attrib['viewBox'].split())
    path = root.find('{http://www.w3.org/2000/svg}path')
    contours = parse_path(path.attrib['d'], curve_steps=CURVE_STEPS)
    largest = max(abs(signed_area(c)) for c in contours)
    # The traced O asset contains two tiny raster-trace specks; they are not part of the ring.
    contours = [c for c in contours if abs(signed_area(c)) >= largest * 0.02]
    contours.sort(key=lambda c: abs(signed_area(c)), reverse=True)
    return contours, (x, y, x + width, y + height), (width, height)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--font', type=Path, default=DEFAULT_FONT)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    font = TTFont(args.font)
    cmap = font.getBestCmap()
    glyph_set = font.getGlyphSet()
    upm = font['head'].unitsPerEm
    spacing = round(LETTER_SPACING_EM * upm)
    chars = 'JibidyOS'
    glyph_data = {}

    source_files = {'J': 'jos-outer-j-mask.svg', 'O': 'jos-o-ring-mask.svg', 'S': 'jos-s-glyph-mask.svg'}
    for char in chars:
        glyph_name = cmap[ord(char)]
        raw = glyph_contours(font, glyph_name)
        # SVGPathPen uses font-space y-up coordinates. Convert to screen-space y-down.
        font_points = [[(x, -y) for x, y in contour] for contour in raw]
        font_box = bounds(font_points)
        target_normalized = normalized(font_points, font_box)
        target_samples = [resample(c, SEGMENTS) for c in target_normalized]
        target_samples.sort(key=lambda c: abs(signed_area(c)), reverse=True)
        target_numbers, target_counts = catmull_rom_numbers(target_samples)
        x_min, y_down_min, x_max, y_down_max = font_box
        # Recover the original font-space bounds for exact baseline positioning.
        glyph_bbox = {'xMin': x_min, 'yMin': -y_down_max, 'xMax': x_max, 'yMax': -y_down_min}
        advance = font['hmtx'][glyph_name][0]
        entry = {
            'target': target_numbers,
            'contours': target_counts,
            'bbox': glyph_bbox,
            'advance': advance,
            'glyphName': glyph_name,
        }
        if char in source_files:
            source_raw, source_view_box, source_dimensions = load_source(source_files[char])
            source_box = bounds(source_raw)
            source_normalized = normalized(source_raw, source_view_box)
            source_samples = [resample(c, SEGMENTS) for c in source_normalized]
            source_samples.sort(key=lambda c: abs(signed_area(c)), reverse=True)
            if len(source_samples) != len(target_samples):
                raise ValueError(f'{char}: source has {len(source_samples)} contours, font has {len(target_samples)}')
            aligned_target = [align_contour(s, t) for s, t in zip(source_samples, target_samples)]
            source_numbers, source_counts = catmull_rom_numbers(source_samples)
            target_numbers, target_counts = catmull_rom_numbers(aligned_target)
            entry.update({
                'source': source_numbers,
                'target': target_numbers,
                'contours': target_counts,
                'sourceBox': {
                    'x': round((source_box[0] - source_view_box[0]) / source_dimensions[0], 8),
                    'y': round((source_box[1] - source_view_box[1]) / source_dimensions[1], 8),
                    'width': round((source_box[2] - source_box[0]) / source_dimensions[0], 8),
                    'height': round((source_box[3] - source_box[1]) / source_dimensions[1], 8),
                },
                'sourceContourCounts': source_counts,
            })
        glyph_data[char] = entry

    # Place every glyph using the same Noto Sans Bold advances, kerning and -0.078em tracking.
    layout = []
    cursor = 0
    previous_name = None
    raw_positions = []
    for index, char in enumerate(chars):
        entry = glyph_data[char]
        glyph_name = entry['glyphName']
        kern = pair_kerning(font, previous_name, glyph_name) if previous_name else 0
        if previous_name:
            cursor += spacing + kern
        bbox = entry['bbox']
        raw_positions.append({
            'char': char,
            'key': char,
            'x': cursor + bbox['xMin'],
            'y': None,
            'width': bbox['xMax'] - bbox['xMin'],
            'height': bbox['yMax'] - bbox['yMin'],
            'maxY': bbox['yMax'],
            'role': 'j' if char == 'J' else 'o' if char == 'O' else 's' if char == 'S' else 'letter',
            'order': index - 1 if char not in 'JOS' else None,
            'kerningBefore': kern,
        })
        cursor += entry['advance']
        previous_name = glyph_name
    baseline_top = max(glyph_data[c]['bbox']['yMax'] for c in chars)
    baseline_bottom = min(glyph_data[c]['bbox']['yMin'] for c in chars)
    min_x = min(item['x'] for item in raw_positions)
    for item in raw_positions:
        item['x'] = round(item['x'] - min_x, 6)
        item['y'] = round(baseline_top - item.pop('maxY'), 6)
        item['width'] = round(item['width'], 6)
        item['height'] = round(item['height'], 6)
        if item['order'] is None:
            item.pop('order')
    wordmark = {
        'text': 'JibidyOS',
        'font': 'Noto Sans Bold',
        'unitsPerEm': upm,
        'letterSpacing': spacing,
        'width': round(cursor - min_x, 6),
        'height': round(baseline_top - baseline_bottom, 6),
        'baselineTop': baseline_top,
        'glyphs': raw_positions,
    }
    payload = {
        'version': 1,
        'font': 'Noto Sans Bold',
        'fontSource': 'Noto project; SIL Open Font License 1.1; resolved system-ui bold on ASQAB',
        'segmentsPerContour': SEGMENTS,
        'glyphs': glyph_data,
        'wordmark': wordmark,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text('/* Generated by tools/wordmark/generate.py. Do not hand-edit. */\n' +
                           'window.JOS_WORDMARK_DATA = ' + json.dumps(payload, separators=(',', ':')) + ';\n',
                           encoding='utf-8')
    print(f'Wrote {args.output.relative_to(ROOT)} ({args.output.stat().st_size:,} bytes)')
    print('Wordmark viewBox:', wordmark['width'], wordmark['height'], 'baseline:', baseline_top)
    for key in 'JOS':
        g = glyph_data[key]
        print(f"{key}: {len(g['contours'])} contours, {len(g['target'])} coordinates, sourceBox={g['sourceBox']}")

if __name__ == '__main__':
    main()
