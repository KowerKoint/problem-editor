// N が最大で、すべての要素が同じ値のケース（-a で値を指定。省略時は A_MAX）
#include "testlib.h"
#include "constraints.h"
using namespace std;

int main(int argc, char* argv[]) {
    registerGen(argc, argv, 1);
    long long v = opt<long long>("a", A_MAX);
    println(N_MAX);
    vector<long long> a(N_MAX, v);
    println(a);
}
