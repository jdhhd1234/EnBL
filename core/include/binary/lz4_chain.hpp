#pragma once
#include <cstddef>
#include <string>
#include <string_view>

// Enfusion이 쓰는 LZ4 블록 묶음을 푼다.
// 블록마다 u24 압축 크기와 u8 마지막 표시가 앞에 있고, 앞 블록의 결과를 사전으로 쓴다.
class Lz4Chain
{
public:
    std::string decompress(std::string_view source, std::size_t size) const;

private:
    void decompressBlock(std::string_view block, std::string& out, std::size_t limit) const;
};
