#include "enfusion/anm_reader.hpp"
#include "json/json_writer.hpp"

#include <cmath>
#include <format>
#include <stdexcept>
#include <utility>

AnmClip AnmReader::read(std::string_view source) const
{
    BinaryReader reader(source);
    if (reader.readBytes(4) != "FORM")
    {
        throw std::runtime_error("not an Enfusion animation");
    }
    reader.readU32BigEndian();
    if (reader.readBytes(4) != "ANIM")
    {
        throw std::runtime_error("not an Enfusion animation");
    }

    const std::string_view version = reader.readBytes(4);
    const std::string_view set = reader.readBytes(reader.readU32BigEndian());
    AnmClip clip;
    if (version == "SET7")
    {
        readHead7(BinaryReader(findChunk(set, "HEAD")), clip);
    }
    else if (version == "SET6")
    {
        BinaryReader rate(findChunk(set, std::string_view("FPS\0", 4)));
        clip.framesPerSecond = rate.readU32();
        readHead6(BinaryReader(findChunk(set, "HEAD")), clip);
    }
    else
    {
        throw std::runtime_error("unsupported animation version " + std::string(version));
    }
    if (clip.frameCount == 0 || clip.framesPerSecond == 0)
    {
        throw std::runtime_error("animation has no frames");
    }

    BinaryReader data(findChunk(set, "DATA"));
    for (AnmBone& bone : clip.bones)
    {
        bone.rotation.width = 4;
        readKeys(data, bone.translation, clip.frameCount);
        readKeys(data, bone.scale, clip.frameCount);
        readKeys(data, bone.rotation, clip.frameCount);
    }
    return clip;
}

std::string AnmReader::toPackage(const AnmClip& clip) const
{
    const JsonWriter json;
    std::string out = std::format("{{\"frames\":{},\"fps\":{},\"bones\":[", clip.frameCount, clip.framesPerSecond);
    for (std::size_t i = 0; i < clip.bones.size(); ++i)
    {
        const AnmBone& bone = clip.bones[i];
        if (i > 0)
        {
            out += ',';
        }
        out += "{\"name\":";
        json.appendString(out, bone.name);
        out += std::format(",\"additive\":{},\"keys\":[{},{},{}]}}", bone.isAdditive,
            bone.translation.keyCount, bone.rotation.keyCount, bone.scale.keyCount);
    }
    out += "]}\n";

    for (const AnmBone& bone : clip.bones)
    {
        appendTrack(out, bone.translation);
        appendTrack(out, bone.rotation);
        appendTrack(out, bone.scale);
    }
    return out;
}

std::string_view AnmReader::findChunk(std::string_view set, std::string_view tag) const
{
    BinaryReader reader(set);
    while (!reader.isAtEnd())
    {
        const std::string_view chunkTag = reader.readBytes(4);
        const std::string_view data = reader.readBytes(reader.readU32BigEndian());
        if (chunkTag == tag)
        {
            return data;
        }
    }
    throw std::runtime_error("animation chunk is missing: " + std::string(tag.substr(0, tag.find('\0'))));
}

void AnmReader::readHead6(BinaryReader reader, AnmClip& clip) const
{
    // 뼈의 개수가 없고, 전체 프레임 수는 뼈마다 되풀이해서 적혀 있다.
    while (!reader.isAtEnd())
    {
        AnmBone bone;
        readRange(reader, bone.translation, 65535.0f);
        readRange(reader, bone.rotation, 65535.0f);
        readRange(reader, bone.scale, 65535.0f);
        const std::uint32_t frameCount = reader.readU16();
        if (!clip.bones.empty() && frameCount != clip.frameCount)
        {
            throw std::runtime_error("animation bones have different lengths");
        }
        clip.frameCount = frameCount;
        readCounts(reader, bone);
        bone.name = reader.readBytes(reader.readU8());
        clip.bones.push_back(std::move(bone));
    }
}

void AnmReader::readHead7(BinaryReader reader, AnmClip& clip) const
{
    clip.frameCount = reader.readU16();
    clip.framesPerSecond = reader.readU16();
    const std::uint16_t boneCount = reader.readU16();
    BinaryReader names(reader.readBytes(reader.readU16()));
    for (std::uint16_t i = 0; i < boneCount; ++i)
    {
        AnmBone bone;
        readCounts(reader, bone);
        const std::uint8_t nameSize = reader.readU8(); // 끝의 NUL 포함
        std::string_view name = names.readBytes(nameSize);
        if (name.empty() || name.back() != '\0')
        {
            throw std::runtime_error("invalid animation bone name");
        }
        name.remove_suffix(1);
        bone.name = name;
        readRange(reader, bone.translation, 1.0f);
        readRange(reader, bone.rotation, 1.0f);
        readRange(reader, bone.scale, 1.0f);
        clip.bones.push_back(std::move(bone));
    }
}

void AnmReader::readRange(BinaryReader& reader, AnmTrack& track, float divisor) const
{
    track.minimum = reader.readFloat();
    track.step = reader.readFloat() / divisor;
    if (!std::isfinite(track.minimum) || !std::isfinite(track.step))
    {
        throw std::runtime_error("invalid animation value range");
    }
}

void AnmReader::readCounts(BinaryReader& reader, AnmBone& bone) const
{
    bone.translation.keyCount = reader.readU16();
    bone.rotation.keyCount = reader.readU16();
    bone.scale.keyCount = reader.readU16();
    bone.isAdditive = (reader.readU8() & 0x01) != 0;
}

void AnmReader::readKeys(BinaryReader& reader, AnmTrack& track, std::uint32_t frameCount) const
{
    // 모든 프레임에 key가 있으면 프레임 번호를 저장하지 않는다.
    const bool hasFrames = track.keyCount < frameCount;
    for (std::uint32_t i = 0; i < track.keyCount; ++i)
    {
        std::uint32_t frame = i;
        if (hasFrames)
        {
            frame = reader.readU16();
        }
        if (frame >= frameCount || (i > 0 && frame <= track.frames.back()))
        {
            throw std::runtime_error("invalid animation key frame");
        }
        track.frames.push_back(frame);
    }
    for (std::size_t i = 0; i < track.keyCount * track.width; ++i)
    {
        track.values.push_back(track.minimum + track.step * reader.readU16());
    }
    convertAxes(track);
}

void AnmReader::convertAxes(AnmTrack& track) const
{
    // 축을 바꾸면 좌표계의 방향이 뒤집히므로 회전의 부호도 바뀐다.
    for (std::size_t i = 0; i < track.values.size(); i += track.width)
    {
        std::swap(track.values[i + 1], track.values[i + 2]);
        if (track.width == 4)
        {
            for (std::size_t axis = 0; axis < 3; ++axis)
            {
                track.values[i + axis] = -track.values[i + axis];
            }
        }
    }
}

void AnmReader::appendTrack(std::string& out, const AnmTrack& track) const
{
    out.append(reinterpret_cast<const char*>(track.frames.data()), track.frames.size() * sizeof(std::uint32_t));
    out.append(reinterpret_cast<const char*>(track.values.data()), track.values.size() * sizeof(float));
}
