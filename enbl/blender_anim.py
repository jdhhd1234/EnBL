"""Blender 내부에서 애니메이션 클립을 Action으로 만든다."""

import json

import bpy
import numpy as np
from mathutils import Quaternion

# 이보다 많이 도는 구간은 Blender의 성분별 보간이 구면 보간과 달라진다.
MAX_TURN_DOT = 0.999


def read_clip(path):
    """core/src/enfusion/anm_reader.cpp가 쓴 순서대로 key를 읽는다."""
    with open(path, "rb") as file:
        clip = json.loads(file.readline())
        data = file.read()
    offset = 0

    def take(count, kind):
        nonlocal offset
        array = np.frombuffer(data, kind, count, offset)
        offset += array.nbytes
        return array

    for bone in clip["bones"]:
        bone["tracks"] = [
            (take(count, "<u4"), take(count * width, "<f4").reshape(-1, width))
            for count, width in zip(bone["keys"], (3, 4, 3))]
    if offset != len(data):
        raise RuntimeError("animation data size mismatch")
    return clip


def slerp(first, second, ratio):
    angle = np.arccos(np.clip(first @ second, -1, 1))
    ratio = ratio[:, None]
    return (np.sin((1 - ratio) * angle) * first
            + np.sin(ratio * angle) * second) / np.sin(angle)


def smooth_rotation(frames, values):
    """이웃한 key가 짧은 쪽으로 돌게 하고, 크게 도는 구간은 프레임마다 채운다."""
    values = values.astype("f8")
    lengths = np.linalg.norm(values, axis=1, keepdims=True)
    values = np.where(lengths > 1e-6, values / np.maximum(lengths, 1e-6),
                      (0, 0, 0, 1))
    for i in range(1, len(values)):
        if values[i] @ values[i - 1] < 0:
            values[i] = -values[i]
    all_frames, all_values = [frames[:1]], [values[:1]]
    for i in range(1, len(frames)):
        gap = int(frames[i]) - int(frames[i - 1])
        if gap > 1 and values[i] @ values[i - 1] < MAX_TURN_DOT:
            steps = np.arange(1, gap)
            all_frames.append(frames[i - 1] + steps)
            all_values.append(slerp(values[i - 1], values[i], steps / gap))
        all_frames.append(frames[i:i + 1])
        all_values.append(values[i:i + 1])
    return np.concatenate(all_frames), np.concatenate(all_values)


def pose_tracks(bone, rest):
    """부모 뼈 기준의 값을 Blender처럼 기본 자세와의 차이로 바꾼다.

    가산(additive) 클립은 기본 자세 위에 더한다. 엔진의 계산 결과와 맞춘 식이다.
    """
    to_rest = np.array(rest.to_3x3().transposed())
    turn = rest.to_quaternion().inverted()
    (frames, moves), rotation, (scale_frames, scales) = bone["tracks"]
    if len(frames):
        if not bone["additive"]:
            moves = moves - np.array(rest.translation)
        yield "location", frames, moves @ to_rest.T
    if len(rotation[0]):
        frames, values = smooth_rotation(*rotation)
        values = values[:, [3, 0, 1, 2]]
        if not bone["additive"]:
            values = np.array([turn @ Quaternion(v) for v in values])
        yield "rotation_quaternion", frames, values
    if len(scale_frames):
        yield "scale", scale_frames, scales


def add_curve(channels, path, index, frames, values, group):
    curve = channels.fcurves.new(path, index=index, group_name=group)
    curve.keyframe_points.add(len(frames))
    points = np.stack([frames, values], axis=1).astype("f4")
    curve.keyframe_points.foreach_set("co", points.ravel())
    linear = bpy.types.Keyframe.bl_rna.properties[
        "interpolation"].enum_items["LINEAR"].value
    curve.keyframe_points.foreach_set("interpolation", [linear] * len(frames))
    curve.update()


def shared_bones(clip, armature):
    """클립의 뼈와 이름이 같은 뼈를 찾는다. 대소문자는 구분하지 않는다."""
    own = {bone.name.lower(): bone for bone in armature.data.bones}
    return [(bone, own[bone["name"].lower()]) for bone in clip["bones"]
            if bone["name"].lower() in own]


def build_action(entry, clip, armature):
    action = bpy.data.actions.new(entry["name"])
    # 어떤 armature도 쓰지 않는 Action은 저장할 때 사라진다.
    action.use_fake_user = True
    action["enfusion_source"] = entry["source"]
    action["enfusion_lines"] = entry["lines"]
    action["enfusion_additive"] = any(b["additive"] for b in clip["bones"])
    action["enfusion_fps"] = clip["fps"]
    action.use_frame_range = True
    action.frame_start = 0
    action.frame_end = clip["frames"] - 1

    slot = action.slots.new("OBJECT", armature.name)
    strip = action.layers.new("Layer").strips.new(type="KEYFRAME")
    channels = strip.channelbag(slot, ensure=True)
    for source, bone in shared_bones(clip, armature):
        rest = bone.matrix_local
        if bone.parent:
            rest = bone.parent.matrix_local.inverted() @ rest
        for key, frames, values in pose_tracks(source, rest):
            path = f'pose.bones["{bpy.utils.escape_identifier(bone.name)}"]'
            for i in range(values.shape[1]):
                add_curve(channels, f"{path}.{key}", i, frames,
                          values[:, i], bone.name)
    return action, slot


def add_clips(entries, armatures):
    """클립마다 뼈가 가장 많이 겹치는 armature에 Action을 만든다."""
    warnings = []
    rows = []
    longest = 0
    for entry in entries:
        clip = read_clip(entry["file"])
        target = max(armatures, default=None,
                     key=lambda a: len(shared_bones(clip, a)))
        shared = shared_bones(clip, target) if target else []
        if not shared:
            warnings.append(f"맞는 뼈가 없어 뺀 애니메이션: {entry['name']}")
            continue
        action, slot = build_action(entry, clip, target)
        if not target.animation_data:
            data = target.animation_data_create()
            data.action = action
            data.action_slot = slot
            longest = max(longest, clip["frames"] - 1)
            bpy.context.scene.render.fps = clip["fps"]
        rows.append({"name": action.name, "armature": target.name,
                     "frames": clip["frames"], "bones": len(shared)})
    if rows:
        scene = bpy.context.scene
        scene.frame_start = 0
        scene.frame_end = longest
        scene.frame_set(0)
    return rows, warnings
