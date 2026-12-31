#pragma once
#include "binary/binary_reader.hpp"

#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

// 뼈 하나의 위치, 회전, 크기 중 한 가지의 key 목록.
struct AnmTrack
{
    std::size_t width = 3; // key 하나의 값 개수. 회전은 4
    std::size_t keyCount = 0;
    float minimum = 0.0f;
    float step = 0.0f;
    std::vector<std::uint32_t> frames;
    std::vector<float> values;
};

// 값은 부모 뼈 기준이고 xob_reader의 뼈처럼 Blender 축(Z가 위)으로 바꿔 둔다.
struct AnmBone
{
    std::string name;
    bool isAdditive = false;
    AnmTrack translation;
    AnmTrack rotation;
    AnmTrack scale;
};

struct AnmClip
{
    std::uint32_t frameCount = 0;
    std::uint32_t framesPerSecond = 0;
    std::vector<AnmBone> bones;
};

// 애니메이션(.anm)을 읽는다. 2025년 이전 버전(SET6)과 현재 버전(SET7)을 지원한다.
// 소리와 발걸음 같은 event는 읽지 않는다.
class AnmReader
{
public:
    // 파일이 잘못되면 std::runtime_error를 던진다.
    AnmClip read(std::string_view source) const;

    // JSON 한 줄 뒤에, 뼈마다 위치/회전/크기의 u32 frame들과 f32 값들을 붙인다.
    // 순서는 enbl/blender_anim.py의 읽는 순서와 같아야 한다.
    std::string toPackage(const AnmClip& clip) const;

private:
    std::string_view findChunk(std::string_view set, std::string_view tag) const;
    void readHead6(BinaryReader reader, AnmClip& clip) const;
    void readHead7(BinaryReader reader, AnmClip& clip) const;
    void readRange(BinaryReader& reader, AnmTrack& track, float divisor) const;
    void readCounts(BinaryReader& reader, AnmBone& bone) const;
    void readKeys(BinaryReader& reader, AnmTrack& track, std::uint32_t frameCount) const;
    void convertAxes(AnmTrack& track) const;
    void appendTrack(std::string& out, const AnmTrack& track) const;
};
