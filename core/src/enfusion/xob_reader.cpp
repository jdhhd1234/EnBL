#include "enfusion/xob_reader.hpp"
#include "binary/binary_reader.hpp"
#include "binary/lz4_chain.hpp"

#include <algorithm>
#include <stdexcept>
#include <utility>

XobModel XobReader::read(std::string_view source)
{
    model = XobModel{};
    strings.clear();

    BinaryReader reader(source);
    if (reader.readBytes(4) != "FORM")
    {
        throw std::runtime_error("not an XOB file");
    }
    reader.readU32();
    const std::string version(reader.readBytes(4));
    if (version != "XOB9")
    {
        throw std::runtime_error("unsupported XOB version: " + version);
    }

    bool hasHead = false;
    while (!reader.isAtEnd() && !hasHead)
    {
        const std::string_view tag = reader.readBytes(4);
        const std::string_view data = reader.readBytes(reader.readU32BigEndian());
        if (tag == "HEAD")
        {
            readHead(data);
            hasHead = true;
        }
    }
    if (!hasHead)
    {
        throw std::runtime_error("XOB has no HEAD chunk");
    }

    for (XobLod& lod : model.lods)
    {
        readLodData(source, lod);
    }
    return std::move(model);
}

void XobReader::readHead(std::string_view data)
{
    BinaryReader reader(data);
    reader.readBytes(44); // 알 수 없는 값, 경계 상자, 반지름
    const std::uint16_t materialCount = reader.readU16();
    const std::uint16_t boneCount = reader.readU16();
    const std::uint8_t lodCount = reader.readU8();
    const std::uint8_t pointCount = reader.readU8();
    reader.readBytes(4); // 알 수 없는 값, volume 수
    const std::uint16_t morphCount = reader.readU16();
    readStrings(reader.readBytes(reader.readU32()));

    for (std::uint16_t i = 0; i < materialCount; ++i)
    {
        XobMaterial material;
        material.name = getString(reader.readU16());
        material.path = getString(reader.readU16());
        model.materials.push_back(std::move(material));
    }
    for (std::uint16_t i = 0; i < boneCount; ++i)
    {
        model.bones.push_back(readBone(reader));
    }
    linkBones();
    reader.readBytes(std::size_t{ pointCount } * 12); // 지면 접촉점
    for (std::uint16_t i = 0; i < morphCount; ++i)
    {
        model.morphNames.push_back(getString(reader.readU32()));
    }
    for (std::uint8_t i = 0; i < lodCount; ++i)
    {
        model.lods.push_back(readLodHeader(reader));
    }
}

void XobReader::readStrings(std::string_view table)
{
    while (!table.empty())
    {
        const std::size_t end = std::min(table.find('\0'), table.size());
        strings.emplace_back(table.substr(0, end));
        table.remove_prefix(std::min(end + 1, table.size()));
    }
}

std::string XobReader::getString(std::size_t index) const
{
    if (index >= strings.size())
    {
        throw std::runtime_error("XOB string index is out of range");
    }
    return strings[index];
}

XobBone XobReader::readBone(BinaryReader& reader) const
{
    XobBone bone;
    bone.name = getString(reader.readU32());

    // Enfusion (x, y, z)는 Blender (x, z, y)다. 축 교환은 거울상이라 회전 방향도 뒤집힌다.
    bone.translation[0] = reader.readFloat();
    bone.translation[2] = reader.readFloat();
    bone.translation[1] = reader.readFloat();
    bone.rotation[0] = -reader.readFloat();
    bone.rotation[2] = -reader.readFloat();
    bone.rotation[1] = -reader.readFloat();
    bone.rotation[3] = reader.readFloat();

    bone.nextSibling = reader.readU16();
    bone.firstChild = reader.readU16();
    return bone;
}

void XobReader::linkBones()
{
    const std::uint16_t none = 0xFFFF;
    std::size_t linkCount = 0;
    for (std::size_t parent = 0; parent < model.bones.size(); ++parent)
    {
        std::uint16_t child = model.bones[parent].firstChild;
        while (child != none)
        {
            ++linkCount;
            if (child >= model.bones.size() || linkCount > model.bones.size())
            {
                throw std::runtime_error("invalid XOB bone hierarchy");
            }
            model.bones[child].parent = static_cast<int>(parent);
            child = model.bones[child].nextSibling;
        }
    }

    for (const XobBone& bone : model.bones)
    {
        int parent = bone.parent;
        std::size_t depth = 0;
        while (parent >= 0)
        {
            ++depth;
            if (depth > model.bones.size())
            {
                throw std::runtime_error("XOB bone hierarchy has a loop");
            }
            parent = model.bones[parent].parent;
        }
    }
}

XobLod XobReader::readLodHeader(BinaryReader& reader) const
{
    if (reader.readBytes(4) != "LZO4")
    {
        throw std::runtime_error("invalid XOB LOD header");
    }
    XobLod lod;
    const std::uint32_t sectionCount = reader.readU32();
    reader.readU32();
    lod.factor = reader.readFloat();
    const std::uint32_t boneBoundsCount = reader.readU32();
    lod.dataOffset = reader.readU32();
    lod.packedSize = reader.readU32();
    lod.size = reader.readU32();
    for (std::uint32_t i = 0; i < sectionCount; ++i)
    {
        lod.sections.push_back(readSection(reader));
    }
    reader.readBytes(std::size_t{ boneBoundsCount } * 28);
    return lod;
}

XobSection XobReader::readSection(BinaryReader& reader) const
{
    XobSection section;
    const std::uint32_t format = reader.readU32();
    section.isSkinned = (format & 0x10000000) != 0;
    section.hasColors = (format & 0x20000000) != 0;
    reader.readBytes(40); // 경계 상자와 알 수 없는 값
    const std::uint32_t triangleCountLow = reader.readU16();
    section.vertexCount = reader.readU16();
    section.tangentVertexCount = reader.readU16();
    section.skinWeightCount = reader.readU16();
    reader.readBytes(4);
    section.material = reader.readU16();
    const std::uint8_t uvSetCount = reader.readU8();
    const std::uint8_t boneCount = reader.readU8();
    reader.readU8(); // 정점당 최대 뼈 수
    const std::uint8_t morphCount = reader.readU8();
    const std::uint32_t triangleCountHigh = reader.readU16();
    section.triangleCount = triangleCountLow | (triangleCountHigh << 16);

    for (std::uint8_t i = 0; i < uvSetCount; ++i)
    {
        XobUvBounds bounds;
        bounds.uMin = reader.readFloat();
        bounds.uMax = reader.readFloat();
        bounds.vMin = reader.readFloat();
        bounds.vMax = reader.readFloat();
        reader.readFloat();
        section.uvBounds.push_back(bounds);
    }
    section.bonePalette = reader.readBytes(boneCount);
    for (std::uint8_t i = 0; i < morphCount; ++i)
    {
        XobSectionMorph morph;
        morph.morph = reader.readU32();
        morph.vertexCount = reader.readU32();
        section.morphs.push_back(morph);
    }
    return section;
}

void XobReader::readLodData(std::string_view source, XobLod& lod) const
{
    if (lod.dataOffset > source.size())
    {
        throw std::runtime_error("XOB LOD data is out of range");
    }
    BinaryReader packedReader(source.substr(lod.dataOffset));
    const Lz4Chain lz4;
    const std::string data = lz4.decompress(packedReader.readBytes(lod.packedSize), lod.size);

    std::size_t uvSetCount = 0;
    for (const XobSection& section : lod.sections)
    {
        lod.isSkinned = lod.isSkinned || section.isSkinned;
        lod.hasColors = lod.hasColors || section.hasColors;
        uvSetCount = std::max(uvSetCount, section.uvBounds.size());
    }
    lod.uvs.resize(uvSetCount);

    BinaryReader reader(data);
    for (const XobSection& section : lod.sections)
    {
        readMesh(reader, section, lod);
    }
    if (!reader.isAtEnd())
    {
        throw std::runtime_error("XOB LOD data has a different size than expected");
    }
}

void XobReader::readMesh(BinaryReader& reader, const XobSection& section, XobLod& lod) const
{
    const std::uint32_t firstVertex = static_cast<std::uint32_t>(lod.positions.size() / 3);
    const std::size_t vertexCount = section.vertexCount;
    if (section.material >= model.materials.size())
    {
        throw std::runtime_error("XOB material index is out of range");
    }

    // 축 교환으로 면이 뒤집히므로 정점 순서를 바꿔 되돌린다.
    for (std::uint32_t i = 0; i < section.triangleCount; ++i)
    {
        const std::uint16_t a = reader.readU16();
        const std::uint16_t b = reader.readU16();
        const std::uint16_t c = reader.readU16();
        if (std::max({ a, b, c }) >= vertexCount)
        {
            throw std::runtime_error("XOB vertex index is out of range");
        }
        lod.indices.insert(lod.indices.end(), { firstVertex + a, firstVertex + c, firstVertex + b });
        lod.triangleMaterials.push_back(section.material);
    }
    reader.readBytes(std::size_t{ section.triangleCount } * 6); // 탄젠트용 같은 삼각형

    std::vector<std::uint32_t> weightIndices;
    for (std::size_t i = 0; i < vertexCount; ++i)
    {
        const float x = reader.readFloat();
        const float y = reader.readFloat();
        const float z = reader.readFloat();
        appendVector(lod.positions, x, y, z);
        if (section.isSkinned)
        {
            weightIndices.push_back(reader.readU32());
        }
    }
    for (std::size_t i = 0; i < vertexCount; ++i)
    {
        appendNormal(lod.normals, reader.readU32());
    }

    if (section.hasColors)
    {
        for (std::size_t i = 0; i < vertexCount; ++i)
        {
            const std::uint32_t bgra = reader.readU32();
            lod.colors.push_back((bgra & 0xFF00FF00) | ((bgra & 0xFF) << 16) | ((bgra >> 16) & 0xFF));
        }
    }
    else if (lod.hasColors)
    {
        lod.colors.resize(lod.colors.size() + vertexCount, 0xFFFFFFFF);
    }

    for (std::size_t i = 0; i < vertexCount; ++i)
    {
        for (std::size_t set = 0; set < section.uvBounds.size(); ++set)
        {
            const XobUvBounds& bounds = section.uvBounds[set];
            const std::uint16_t u = reader.readU16();
            const std::uint16_t v = reader.readU16();
            lod.uvs[set].push_back(unpackUv(u, bounds.uMin, bounds.uMax));
            lod.uvs[set].push_back(1.0f - unpackUv(v, bounds.vMin, bounds.vMax));
        }
    }
    for (std::vector<float>& uvs : lod.uvs)
    {
        uvs.resize((firstVertex + vertexCount) * 2, 0.0f);
    }

    // 탄젠트는 Blender가 UV와 노멀로 다시 계산한다.
    const std::size_t frameCount = std::max<std::size_t>(section.uvBounds.size(), 1);
    reader.readBytes(section.tangentVertexCount * (4 + 8 * frameCount));

    readSkin(reader, section, weightIndices, lod);

    for (const XobSectionMorph& header : section.morphs)
    {
        if (header.morph >= model.morphNames.size())
        {
            throw std::runtime_error("XOB morph index is out of range");
        }
        XobMorph morph;
        morph.morph = header.morph;
        for (std::uint32_t i = 0; i < header.vertexCount; ++i)
        {
            const std::uint32_t vertex = reader.readU32();
            if (vertex >= vertexCount)
            {
                throw std::runtime_error("XOB morph vertex is out of range");
            }
            morph.vertices.push_back(firstVertex + vertex);
            const float x = reader.readFloat();
            const float y = reader.readFloat();
            const float z = reader.readFloat();
            appendVector(morph.offsets, x, y, z);
            reader.readU32();
        }
        lod.morphs.push_back(std::move(morph));
    }
}

void XobReader::readSkin(BinaryReader& reader, const XobSection& section,
    const std::vector<std::uint32_t>& weightIndices, XobLod& lod) const
{
    std::vector<std::uint32_t> bones;
    std::vector<float> weights;
    if (section.isSkinned)
    {
        for (std::uint16_t i = 0; i < section.skinWeightCount; ++i)
        {
            const std::string_view paletteIndices = reader.readBytes(4);
            float rest = 1.0f;
            for (std::size_t slot = 0; slot < 4; ++slot)
            {
                // 앞의 세 weight만 저장되어 있고, 네 번째는 합이 1이 되게 하는 값이다.
                float weight = std::max(rest, 0.0f);
                if (slot < 3)
                {
                    weight = reader.readFloat();
                    rest -= weight;
                }
                const std::size_t paletteIndex = static_cast<unsigned char>(paletteIndices[slot]);
                std::uint32_t bone = 0;
                if (paletteIndex < section.bonePalette.size())
                {
                    bone = static_cast<unsigned char>(section.bonePalette[paletteIndex]);
                }
                else if (weight > 0.001f)
                {
                    throw std::runtime_error("XOB bone palette index is out of range");
                }
                if (bone >= model.bones.size())
                {
                    throw std::runtime_error("XOB bone index is out of range");
                }
                bones.push_back(bone);
                weights.push_back(weight);
            }
        }
    }

    for (const std::uint32_t index : weightIndices)
    {
        if (index >= section.skinWeightCount)
        {
            throw std::runtime_error("XOB skin weight index is out of range");
        }
        for (std::size_t slot = 0; slot < 4; ++slot)
        {
            lod.skinBones.push_back(bones[index * 4 + slot]);
            lod.skinWeights.push_back(weights[index * 4 + slot]);
        }
    }
    if (lod.isSkinned)
    {
        lod.skinBones.resize(lod.positions.size() / 3 * 4, 0);
        lod.skinWeights.resize(lod.positions.size() / 3 * 4, 0.0f);
    }
}

void XobReader::appendVector(std::vector<float>& out, float x, float y, float z) const
{
    out.insert(out.end(), { x, z, y });
}

void XobReader::appendNormal(std::vector<float>& out, std::uint32_t packed) const
{
    const float x = static_cast<float>(packed >> 21) / 1023.0f - 1.0f;
    const float y = static_cast<float>((packed >> 10) & 0x7FF) / 1023.0f - 1.0f;
    const float z = static_cast<float>(packed & 0x3FF) / 511.0f - 1.0f;
    appendVector(out, x, y, z);
}

float XobReader::unpackUv(std::uint16_t value, float minimum, float maximum) const
{
    const float ratio = static_cast<float>(static_cast<std::int16_t>(value)) / 32767.0f * 0.5f + 0.5f;
    return minimum + (maximum - minimum) * ratio;
}
