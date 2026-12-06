package com.example.core;

import com.example.api.ApiService;
import com.example.cycle.CycleNode;
import com.example.infra.Repo;

public class CoreEngine implements ApiService {
    public String status() {
        return Repo.class.getSimpleName() + CycleNode.class.getSimpleName();
    }
}
