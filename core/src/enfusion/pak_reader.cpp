#include "enfusion/pak_reader.hpp"
#include "binary/binary_reader.hpp"

#include <fstream>
#include <stdexcept>
#include <utility>

std::vector<PakEntry> PakReader::readEntries(const std::filesystem::path& path)
{
    entries.clear();
    std::ifstream file(path, std::ios::binary);
    std::string header(12, '\0');
    if (!file.read(header.data(), 12) || !header.starts_with("FORM") || !header.ends_with("PAC1"))
    {
        throw std::runtime_error("not an Enfusion pak");
    }

    const std::uintmax_t fileSize = std::filesystem::file_size(path);
    std::string chunkHeader(8, '\0');
    while (file.read(chunkHeader.data(), 8))
    {
        BinaryReader chunkReader(chunkHeader);
        const std::string_view tag = chunkReader.readBytes(4);
        const std::uint32_t size = chunkReader.readU32BigEndian();
        if (size > fileSize)
        {
            throw std::runtime_error("invalid pak chunk size");
        }
        if (tag != "FILE")
        {
            file.seekg(size, std::ios::cur);
            continue;
        }

        std::string tree(size, '\0');
        if (!file.read(tree.data(), size))
        {
            throw std::runtime_error("pak file list is cut off");
        }
        BinaryReader reader(tree);
        readNode(reader, "", 0);
        return std::move(entries);
    }
    throw std::runtime_error("pak has no file list");
}

void PakReader::readNode(BinaryReader& reader, const std::string& parent, int depth)
{
    if (depth > 128)
    {
        throw std::runtime_error("pak folders are nested too deep");
    }
    const std::uint8_t kind = reader.readU8();
    std::string path(reader.readBytes(reader.readU8()));
    if (!parent.empty())
    {
        path = parent + "/" + path;
    }

    if (kind == 0)
    {
        const std::uint32_t count = reader.readU32();
        for (std::uint32_t i = 0; i < count; ++i)
        {
            readNode(reader, path, depth + 1);
        }
        return;
    }
    if (kind != 1)
    {
        throw std::runtime_error("unknown pak entry type");
    }

    PakEntry entry;
    entry.path = std::move(path);
    entry.offset = reader.readU32();
    entry.packedSize = reader.readU32();
    entry.size = reader.readU32();
    reader.readBytes(6);
    entry.isCompressed = reader.readU8() != 0;
    reader.readBytes(5); // 압축 레벨과 시간
    entries.push_back(std::move(entry));
}
