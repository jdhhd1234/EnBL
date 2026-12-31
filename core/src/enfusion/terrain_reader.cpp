#include "enfusion/terrain_reader.hpp"
#include "json/json_writer.hpp"

#include <algorithm>
#include <bit>
#include <cmath>
#include <stdexcept>

TerrainInfo TerrainReader::readInfo(std::string_view source) const
{
    checkVersion(source);
    TerrainInfo info;
    BinaryReader head(findChunk(source, "HEAD"));
    info.verticesX = head.readU32();
    info.verticesZ = head.readU32();
    info.blockVertices = head.readU32();
    info.blocksPerTile = head.readU32();
    info.cellSize = head.readFloat();
    if (info.verticesX < 2 || info.verticesZ < 2 || info.blockVertices < 2 || info.blocksPerTile == 0
        || !std::isfinite(info.cellSize) || info.cellSize <= 0.0f)
    {
        throw std::runtime_error("invalid terrain size");
    }

    BinaryReader materials(findChunk(source, "MATS"));
    materials.readU16(); // 표면 weight의 비트 수
    while (!materials.isAtEnd())
    {
        std::string_view path = materials.readBytes(materials.readU32());
        if (path.empty() || path.back() != '\0')
        {
            throw std::runtime_error("invalid terrain material path");
        }
        path.remove_suffix(1);
        info.materials.emplace_back(path);
    }
    return info;
}

std::string TerrainReader::toJson(const TerrainInfo& info) const
{
    const JsonWriter json;
    std::string out = "{\"tile_cells\":" + std::to_string((info.blockVertices - 1) * info.blocksPerTile);
    out += ",\"cells\":[" + std::to_string(info.verticesX - 1) + "," + std::to_string(info.verticesZ - 1) + "]";
    out += ",\"cell_size\":" + std::to_string(info.cellSize) + ",\"materials\":[";
    for (std::size_t i = 0; i < info.materials.size(); ++i)
    {
        if (i > 0)
        {
            out += ',';
        }
        json.appendString(out, info.materials[i]);
    }
    return out += "]}";
}

std::string TerrainReader::readMaterials(std::string_view source)
{
    const std::uint32_t blockSize = 64; // version 9 재질 지도의 해상도
    checkVersion(source);

    // 블록 수를 알아야 조각의 크기가 정해지므로 먼저 나눈다.
    std::vector<std::string_view> blocks;
    BinaryReader reader(findChunk(source, "TMAT"));
    while (!reader.isAtEnd())
    {
        if (reader.readBytes(4) != "BMAT")
        {
            throw std::runtime_error("invalid terrain material block");
        }
        blocks.push_back(reader.readBytes(reader.readU32BigEndian()));
    }
    const std::uint32_t blocksPerSide = static_cast<std::uint32_t>(std::lround(std::sqrt(blocks.size())));
    if (blocks.empty() || blocks.size() > 4096 || blocks.size() != std::size_t(blocksPerSide) * blocksPerSide)
    {
        throw std::runtime_error("invalid terrain block count");
    }

    side = blocksPerSide * blockSize;
    texels.assign(std::size_t(side) * side, 0);
    for (const std::string_view data : blocks)
    {
        BinaryReader block(data);
        const std::uint32_t x = block.readU16();
        const std::uint32_t z = block.readU16();
        std::uint16_t root = 0;
        const TerrainMaterialMap map = readMap(block, root);
        // 블록 좌표는 지형 전체 기준이고, 조각은 블록 수의 배수에서 시작한다.
        fill(map, root, { x % blocksPerSide * blockSize, z % blocksPerSide * blockSize, blockSize });
    }

    std::string out;
    out.reserve(4 + texels.size() * 2);
    for (int shift = 0; shift < 32; shift += 8)
    {
        out += static_cast<char>((side >> shift) & 0xFF);
    }
    for (const std::uint16_t texel : texels)
    {
        out += static_cast<char>(texel & 0xFF);
        out += static_cast<char>(texel >> 8);
    }
    return out;
}

std::string_view TerrainReader::findChunk(std::string_view source, std::string_view tag) const
{
    BinaryReader reader(source);
    if (reader.readBytes(4) != "FORM")
    {
        throw std::runtime_error("not an Enfusion terrain");
    }
    reader.readU32BigEndian();
    if (reader.readBytes(4) != "TERR")
    {
        throw std::runtime_error("not an Enfusion terrain");
    }
    while (!reader.isAtEnd())
    {
        const std::string_view chunkTag = reader.readBytes(4);
        const std::string_view data = reader.readBytes(reader.readU32BigEndian());
        if (chunkTag == tag)
        {
            return data;
        }
    }
    throw std::runtime_error("terrain chunk is missing: " + std::string(tag));
}

void TerrainReader::checkVersion(std::string_view source) const
{
    BinaryReader reader(findChunk(source, "VERS"));
    const std::uint32_t version = reader.readU32();
    if (version != 9)
    {
        throw std::runtime_error("unsupported terrain version " + std::to_string(version));
    }
}

TerrainMaterialMap TerrainReader::readMap(BinaryReader& reader, std::uint16_t& root) const
{
    const std::uint16_t materialFlag = 0x8000;
    TerrainMaterialMap map;
    const std::uint16_t materialCount = reader.readU16();
    for (std::uint16_t i = 0; i < materialCount; ++i)
    {
        map.materials.push_back(reader.readU16());
    }
    root = materialFlag;
    if (reader.isAtEnd())
    {
        return map; // 첫 재질이 블록 전체를 덮는다.
    }

    const std::uint16_t nodeCount = reader.readU16();
    root = reader.readU16();
    for (std::uint32_t i = 0; i < nodeCount * 4u; ++i)
    {
        map.nodes.push_back(reader.readU16());
    }
    if (reader.isAtEnd())
    {
        return map;
    }

    const std::uint32_t largestIndex = std::max<std::uint32_t>(materialCount, 2) - 1;
    map.bitsPerTexel = static_cast<std::uint32_t>(std::bit_width(largestIndex));
    const std::uint16_t bitmapCount = reader.readU16();
    for (std::uint16_t i = 0; i < bitmapCount; ++i)
    {
        TerrainBitmap bitmap;
        const std::uint32_t texelCount = reader.readU32();
        bitmap.side = static_cast<std::uint32_t>(std::lround(std::sqrt(texelCount)));
        if (texelCount == 0 || texelCount > 65536 || bitmap.side * bitmap.side != texelCount)
        {
            throw std::runtime_error("invalid terrain bitmap");
        }
        bitmap.data = reader.readBytes((std::size_t(texelCount) * map.bitsPerTexel + 7) / 8);
        map.bitmaps.push_back(bitmap);
    }
    return map;
}

void TerrainReader::fill(const TerrainMaterialMap& map, std::uint16_t node, const TerrainArea& area)
{
    if (node & 0x8000)
    {
        const std::uint16_t material = getMaterial(map, node & 0x7FFF);
        for (std::uint32_t z = area.z; z < area.z + area.size; ++z)
        {
            std::fill_n(texels.begin() + std::size_t(z) * side + area.x, area.size, material);
        }
        return;
    }
    if (node & 0x4000)
    {
        const std::size_t index = node & 0x3FFF;
        if (index >= map.bitmaps.size())
        {
            throw std::runtime_error("invalid terrain bitmap index");
        }
        fillBitmap(map, map.bitmaps[index], area);
        return;
    }

    // 크기가 1이면 더 나눌 수 없다. 자기 자신을 가리키는 노드도 여기서 끝난다.
    const std::uint32_t half = area.size / 2;
    if (half == 0 || node * std::size_t(4) + 3 >= map.nodes.size())
    {
        throw std::runtime_error("invalid terrain material node");
    }
    for (std::uint32_t i = 0; i < 4; ++i)
    {
        fill(map, map.nodes[node * std::size_t(4) + i], { area.x + i % 2 * half, area.z + i / 2 * half, half });
    }
}

void TerrainReader::fillBitmap(const TerrainMaterialMap& map, const TerrainBitmap& bitmap, const TerrainArea& area)
{
    for (std::uint32_t z = 0; z < area.size; ++z)
    {
        for (std::uint32_t x = 0; x < area.size; ++x)
        {
            const std::uint32_t texel = z * bitmap.side / area.size * bitmap.side + x * bitmap.side / area.size;
            std::uint32_t index = 0;
            for (std::uint32_t i = 0; i < map.bitsPerTexel; ++i)
            {
                const std::size_t bit = std::size_t(texel) * map.bitsPerTexel + i;
                const std::uint32_t byte = static_cast<unsigned char>(bitmap.data[bit / 8]);
                index |= ((byte >> (bit % 8)) & 1u) << i;
            }
            texels[std::size_t(area.z + z) * side + area.x + x] = getMaterial(map, index);
        }
    }
}

std::uint16_t TerrainReader::getMaterial(const TerrainMaterialMap& map, std::uint32_t index) const
{
    if (index >= map.materials.size())
    {
        throw std::runtime_error("invalid terrain material index");
    }
    return map.materials[index];
}
