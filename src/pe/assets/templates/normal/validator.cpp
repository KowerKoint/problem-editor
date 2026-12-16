#include "testlib.h"
#include "constraints.h"
using namespace std;

int main(int argc, char* argv[]) {
    registerValidation(argc, argv);
    // 部分点がある場合: validator.group() に小課題名が入る（小課題の外で呼ばれたときは空文字列）
    // if (validator.group() == "small") n_max = SMALL_N_MAX;
    int n = inf.readInt(N_MIN, N_MAX, "N");
    inf.readEoln();
    inf.readLongs(n, A_MIN, A_MAX, "A");
    inf.readEoln();
    inf.readEof();
}
