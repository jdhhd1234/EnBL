#pragma once
#include "binary/binary_reader.hpp"

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

struct TerrainInfo
{
    std::uint32_t verticesX = 0;
    std::uint32_t verticesZ = 0;
    std::uint32_t blockVertices = 0;
    std::uint32_t blocksPerTile = 0;
    float cellSize = 0.0f;
    std::vector<std::string> materials; // "{GUID}경로.emat"
};

struct TerrainBitmap
{
    std::uint32_t side = 0;
    std::string_view data;
};

// 블록 하나의 표면 재질 지도. 정사각형을 넷으로 나누는 quadtree다.
struct TerrainMaterialMap
{
    std::vector<std::uint16_t> materials;
    std::vector<std::uint16_t> nodes; // 노드마다 자식 네 개
    std::vector<TerrainBitmap> bitmaps;
    std::uint32_t bitsPerTexel = 1;
};

struct TerrainArea
{
    std::uint32_t x = 0;
    std::uint32_t z = 0;
    std::uint32_t size = 0;
};

// Enfusion 지형(.terr)과 지형 조각(.ttile)을 읽는다.
// 포맷 출처: arma-file-formats-rs (MIT)
class TerrainReader
{
public:
    TerrainInfo readInfo(std::string_view source) const;
    std::string toJson(const TerrainInfo& info) const;

    // 조각의 1 texel마다 재질 번호를 담은 배열. u32 한 변 길이 뒤에 u16이 x, z 순서로 온다.
    std::string readMaterials(std::string_view source);

private:
    std::string_view findChunk(std::string_view source, std::string_view tag) const;
    void checkVersion(std::string_view source) const;
    TerrainMaterialMap readMap(BinaryReader& reader, std::uint16_t& root) const;
    void fill(const TerrainMaterialMap& map, std::uint16_t node, const TerrainArea& area);
    void fillBitmap(const TerrainMaterialMap& map, const TerrainBitmap& bitmap, const TerrainArea& area);
    std::uint16_t getMaterial(const TerrainMaterialMap& map, std::uint32_t index) const;

    std::vector<std::uint16_t> texels;
    std::uint32_t side = 0;
};
