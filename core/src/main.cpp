#include "app/core_app.hpp"

#include <exception>
#include <iostream>
#include <string>
#include <vector>

int main(int argc, char* argv[])
{
    try
    {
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
