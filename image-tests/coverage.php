<?php
declare(strict_types=1);
namespace ImageTests;
function coverageFixture(int $number): int
{
    if ($number > 0) {
        return $number * 2;
    }
    return 0;
}
