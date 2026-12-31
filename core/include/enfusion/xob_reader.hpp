#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

class BinaryReader;

struct XobMaterial
{
    std::string name;
    std::string path; // "{GUID}경로.emat"
};

// 부모 뼈 기준의 위치와 회전. 좌표는 Blender 기준이다.
struct XobBone
{
    std::string name;
    std::array<float, 3> translation{};
    std::array<float, 4> rotation{}; // x, y, z, w
    int parent = -1;
    std::uint16_t nextSibling = 0xFFFF;
    std::uint16_t firstChild = 0xFFFF;
};

struct XobMorph
{
    std::uint32_t morph = 0;
    std::vector<std::uint32_t> vertices;
    std::vector<float> offsets;
};

struct XobUvBounds
{
    float uMin = 0.0f;
    float uMax = 0.0f;
    float vMin = 0.0f;
    float vMax = 0.0f;
};

struct XobSectionMorph
{
    std::uint32_t morph = 0;
    std::uint32_t vertexCount = 0;
};

// 머티리얼 하나를 쓰는 LOD 조각의 설명.
struct XobSection
{
    std::uint32_t triangleCount = 0;
    std::uint16_t vertexCount = 0;
    std::uint16_t tangentVertexCount = 0;
    std::uint16_t skinWeightCount = 0;
    std::uint16_t material = 0;
    bool isSkinned = false;
    bool hasColors = false;
    std::vector<XobUvBounds> uvBounds;
    std::string bonePalette;
    std::vector<XobSectionMorph> morphs;
};

// 모든 조각을 하나로 합친 LOD. 좌표, 면 방향, UV는 Blender 기준이다.
struct XobLod
{
    float factor = 0.0f;
    std::uint32_t dataOffset = 0;
    std::uint32_t packedSize = 0;
    std::uint32_t size = 0;
    bool isSkinned = false;
    bool hasColors = false;
    std::vector<XobSection> sections;

    std::vector<std::uint32_t> indices;
    std::vector<std::uint32_t> triangleMaterials;
    std::vector<float> positions;
    std::vector<float> normals;
    std::vector<std::vector<float>> uvs;
    std::vector<std::uint32_t> colors; // R, G, B, A 바이트 순서
    std::vector<std::uint32_t> skinBones; // 정점마다 4개
    std::vector<float> skinWeights;       // 정점마다 4개
    std::vector<XobMorph> morphs;
};

struct XobModel
{
    std::vector<XobMaterial> materials;
    std::vector<XobBone> bones;
    std::vector<std::string> morphNames;
    std::vector<XobLod> lods;
};

// Enfusion 모델(.xob, XOB9)을 읽는다.
// 포맷 정보: https://github.com/arma-tools/arma-file-formats-rs (MIT)
class XobReader
{
public:
    XobModel read(std::string_view source);

private:
    void readHead(std::string_view data);
    void readStrings(std::string_view table);
    std::string getString(std::size_t index) const;
    XobBone readBone(BinaryReader& reader) const;
    void linkBones();
    XobLod readLodHeader(BinaryReader& reader) const;
    XobSection readSection(BinaryReader& reader) const;
    void readLodData(std::string_view source, XobLod& lod) const;
    void readMesh(BinaryReader& reader, const XobSection& section, XobLod& lod) const;
    void readSkin(BinaryReader& reader, const XobSection& section,
        const std::vector<std::uint32_t>& weightIndices, XobLod& lod) const;
    void appendVector(std::vector<float>& out, float x, float y, float z) const;
    void appendNormal(std::vector<float>& out, std::uint32_t packed) const;
    float unpackUv(std::uint16_t value, float minimum, float maximum) const;

    std::vector<std::string> strings;
    XobModel model;
};
