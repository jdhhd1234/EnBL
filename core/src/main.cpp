#include "app/core_app.hpp"

#include <fcntl.h>
#include <io.h>

#include <cstdio>
#include <exception>
#include <iostream>
#include <string>
#include <vector>

int main(int argc, char* argv[])
{
    try
    {
        // 모델과 텍스처를 그대로 주고받도록 Windows의 줄바꿈 변환을 끈다.
        _setmode(_fileno(stdin), _O_BINARY);
        _setmode(_fileno(stdout), _O_BINARY);
        std::ios::sync_with_stdio(false);
        CoreApp app;
        return app.run(std::vector<std::string>(argv + 1, argv + argc));
    }
    catch (const std::exception& exception)
    {
        std::cerr << exception.what() << '\n';
        return 1;
    }
}
