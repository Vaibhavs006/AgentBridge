package com.acme.billing;

import com.acme.billing.model.Invoice;
import java.util.List;
import org.springframework.web.client.RestTemplate;

public class BillingService {
    private final RestTemplate rest = new RestTemplate();

    public String processInvoices(List<Invoice> invoices) {
        for (Invoice i : invoices) {
            if (i.total() > 0 && i.isOpen()) {
                rest.postForObject("https://pay", i, String.class);
            }
        }
        switch (invoices.size()) {
            case 0: return "none";
            default: return "done";
        }
    }

    public int size() { return 1; }
}
