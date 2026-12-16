#include <bits/stdc++.h>
using namespace std;

int main() {
    long long n;
    cin >> n;
    long long lo = 1, hi = n;
    while (lo < hi) {
        long long mid = (lo + hi) / 2;
        cout << "? " << mid << endl;
        string r;
        cin >> r;
        if (r == "=") lo = hi = mid;
        else if (r == "<") hi = mid - 1;
        else lo = mid + 1;
    }
    cout << "! " << lo << endl;
}
