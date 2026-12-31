#include "enfusion/edds_converter.hpp"
#include "binary/binary_reader.hpp"
#include "binary/lz4_chain.hpp"

#include <algorithm>
#include <cstdint>
#include <stdexcept>

std::string EddsConverter::toDds(std::string_view source, std::uint32_t maxSize) const
{
    const std::size_t heightOffset = 12;
    const std::size_t widthOffset = 16;
    const std::size_t mipCountOffset = 28;
    const std::size_t fourCcOffset = 84;

    BinaryReader reader(source);
    std::string header(reader.readBytes(128));
    if (!header.starts_with("DDS "))
    {
        throw std::runtime_error("not an EDDS file");
    }
    if (header.substr(fourCcOffset, 4) == "DX10")
    {
        header += reader.readBytes(20);
    }

    const std::string_view firstTag = source.substr(reader.getPosition()).substr(0, 4);
    if (firstTag != "COPY" && firstTag != "LZ4 ")
    {
        return std::string(source); // mipmap 표가 없는 파일은 이미 일반 DDS다.
    }

    BinaryReader countReader(source.substr(mipCountOffset, 4));
    const std::uint32_t mipCount = std::max<std::uint32_t>(countReader.readU32(), 1);
    if (mipCount > 32)
    {
        throw std::runtime_error("invalid EDDS mipmap count");
    }

    BinaryReader sizeFields(source.substr(heightOffset, 8));
    const std::uint32_t height = sizeFields.readU32();
    const std::uint32_t width = sizeFields.readU32();
    std::uint32_t skippedMips = 0;
    while (maxSize > 0 && skippedMips + 1 < mipCount && (std::max(width, height) >> skippedMips) > maxSize)
    {
        ++skippedMips;
    }

    // 표와 데이터 모두 작은 mipmap부터 있으므로 마지막 것이 원본 크기다.
    std::string_view tag;
    std::size_t skipSize = 0;
    std::size_t lastSize = 0;
    for (std::uint32_t i = 0; i < mipCount; ++i)
    {
        const std::string_view currentTag = reader.readBytes(4);
        const std::uint32_t currentSize = reader.readU32();
        if (i + skippedMips < mipCount)
        {
            skipSize += lastSize;
            tag = currentTag;
            lastSize = currentSize;
        }
    }
    reader.readBytes(skipSize);
    const std::string_view stored = reader.readBytes(lastSize);

    writeSize(header, mipCountOffset, 1);
    writeSize(header, heightOffset, std::max<std::uint32_t>(height >> skippedMips, 1));
    writeSize(header, widthOffset, std::max<std::uint32_t>(width >> skippedMips, 1));
    if (tag == "COPY")
    {
        return header += stored;
    }
    if (tag != "LZ4 ")
    {
        throw std::runtime_error("unknown EDDS mipmap storage");
    }
    BinaryReader sizeReader(stored);
    const std::uint32_t size = sizeReader.readU32();
    const Lz4Chain lz4;
    return header += lz4.decompress(stored.substr(4), size);
}

void EddsConverter::writeSize(std::string& header, std::size_t offset, std::uint32_t value) const
{
    for (std::size_t i = 0; i < 4; ++i)
    {
        header[offset + i] = static_cast<char>((value >> (8 * i)) & 0xFF);
    }
}
