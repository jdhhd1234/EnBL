#include "binary/lz4_chain.hpp"
#include "binary/binary_reader.hpp"

#include <cstdint>
#include <stdexcept>

std::string Lz4Chain::decompress(std::string_view source, std::size_t size) const
{
    // LZ4의 최대 압축률은 약 255배다. 손상된 크기 값으로 메모리를 과하게 잡지 않게 한다.
    if (size / 256 > source.size())
    {
        throw std::runtime_error("invalid LZ4 size");
    }

    std::string out;
    out.reserve(size);
    BinaryReader reader(source);
    bool isLast = false;
    while (!isLast)
    {
        const std::uint32_t header = reader.readU32();
        isLast = (header >> 24) != 0;
        decompressBlock(reader.readBytes(header & 0x00FFFFFF), out, size);
    }
    if (out.size() != size)
    {
        throw std::runtime_error("LZ4 data has a different size than expected");
    }
    return out;
}

void Lz4Chain::decompressBlock(std::string_view block, std::string& out, std::size_t limit) const
{
    BinaryReader reader(block);
    while (!reader.isAtEnd())
    {
        const std::uint8_t token = reader.readU8();

        std::size_t literalLength = token >> 4;
        std::uint8_t extra = 255;
        while (literalLength >= 15 && extra == 255)
        {
            extra = reader.readU8();
            literalLength += extra;
        }
        if (literalLength > limit - out.size())
        {
            throw std::runtime_error("LZ4 output is too long");
        }
        out += reader.readBytes(literalLength);
        if (reader.isAtEnd())
        {
            return; // 마지막 묶음에는 literal만 있다.
        }

        const std::size_t offset = reader.readU16();
        std::size_t matchLength = token & 0x0F;
        extra = 255;
        while (matchLength >= 15 && extra == 255)
        {
            extra = reader.readU8();
            matchLength += extra;
        }
        matchLength += 4;
        if (offset == 0 || offset > out.size() || matchLength > limit - out.size())
        {
            throw std::runtime_error("invalid LZ4 match");
        }
        // 원본과 대상이 겹칠 수 있어서 한 바이트씩 복사한다.
        for (std::size_t i = 0; i < matchLength; ++i)
        {
            out += out[out.size() - offset];
        }
    }
}
