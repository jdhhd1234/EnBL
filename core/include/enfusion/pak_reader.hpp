#pragma once
#include <cstdint>
#include <filesystem>
#include <string>
#include <vector>

class BinaryReader;

struct PakEntry
{
    std::string path;
    std::uint32_t offset = 0;
    std::uint32_t packedSize = 0;
    std::uint32_t size = 0;
    bool isCompressed = false; // zlib
};

// .pak의 파일 목록을 읽는다. 파일 내용은 읽지 않는다.
class PakReader
{
public:
    std::vector<PakEntry> readEntries(const std::filesystem::path& path);

private:
    void readNode(BinaryReader& reader, const std::string& parent, int depth);

    std::vector<PakEntry> entries;
};
